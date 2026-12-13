from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
import json
import logging
from pathlib import Path

from crawler.http_client import HttpClient
from crawler.media import process_exhibition_media
from crawler.models import (
    CrawlDataset,
    ExhibitionRecord,
    RawExhibition,
    Venue,
    VenueCrawlStatus,
)
from crawler.parsers.base import VenueParser, enrich_from_detail_page

logger = logging.getLogger(__name__)
JST = timezone(timedelta(hours=9))


def now_jst_iso() -> str:
    return datetime.now(JST).replace(microsecond=0).isoformat()


def load_existing_dataset(json_path: Path) -> dict[str, list[ExhibitionRecord]]:
    """Load previous ExhibitionRecords grouped by venue_id for fallback protection & thumb reuse."""
    grouped: dict[str, list[ExhibitionRecord]] = {}
    if not json_path.exists():
        return grouped
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        for item in data.get("exhibitions", []):
            rec = ExhibitionRecord.from_dict(item)
            grouped.setdefault(rec.venue_id, []).append(rec)
    except Exception as exc:
        logger.warning("Failed to load existing exhibitions.json (%s): %s", json_path, exc)
    return grouped


def is_relevant_exhibition(
    raw: RawExhibition,
    today: date,
    keep_ended_days: int = 14,
) -> bool:
    """Keep ongoing, upcoming, undated-current, and recently-ended exhibitions."""
    if not raw.title or not raw.title.strip():
        return False
    if not raw.url or not raw.url.strip():
        return False
    if raw.end_date:
        try:
            ed = date.fromisoformat(raw.end_date)
            if ed < (today - timedelta(days=keep_ended_days)):
                return False
        except ValueError:
            pass
    return True


def deduplicate_raw(items: list[RawExhibition]) -> list[RawExhibition]:
    seen: dict[str, RawExhibition] = {}
    for item in items:
        norm_title = "".join(item.title.split())
        key = f"{item.url.split('#')[0]}::{norm_title}"
        if key not in seen:
            seen[key] = item
        else:
            prev = seen[key]
            # Merge missing fields if duplicate card appears in "current" and "upcoming" tabs
            if not prev.start_date and item.start_date:
                prev.start_date = item.start_date
                prev.end_date = item.end_date
            if not prev.date_text and item.date_text:
                prev.date_text = item.date_text
            if not prev.image_url and item.image_url:
                prev.image_url = item.image_url
            if not prev.flyer_pdf_url and item.flyer_pdf_url:
                prev.flyer_pdf_url = item.flyer_pdf_url
    return list(seen.values())


def save_warning_fixture(
    fixtures_dir: Path,
    venue: Venue,
    reason: str,
    raw_html: str | None,
) -> str | None:
    try:
        vdir = fixtures_dir / venue.id
        vdir.mkdir(parents=True, exist_ok=True)
        html_path = vdir / "latest.html"
        meta_path = vdir / "meta.json"
        if raw_html:
            html_path.write_text(raw_html, encoding="utf-8")
        meta = {
            "venue_id": venue.id,
            "venue_name": venue.name,
            "list_url": venue.list_url,
            "captured_at": now_jst_iso(),
            "reason": reason,
            "has_html": bool(raw_html),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(html_path if raw_html else meta_path)
    except Exception as exc:
        logger.warning("Could not write fixture for %s: %s", venue.id, exc)
        return None


def crawl_single_venue(
    venue: Venue,
    parser: VenueParser,
    client: HttpClient,
    thumbs_dir: Path,
    fixtures_dir: Path,
    previous_records: list[ExhibitionRecord],
    *,
    today: date,
    keep_ended_days: int = 14,
    skip_media: bool = False,
    force_media: bool = False,
    max_items_per_venue: int = 12,
) -> tuple[list[ExhibitionRecord], VenueCrawlStatus]:
    checked_at = now_jst_iso()
    raw_html: str | None = None

    try:
        raw_items, raw_html = parser.parse(client, venue)
    except Exception as exc:
        reason = f"Parser exception: {type(exc).__name__}: {exc}"
        logger.warning("[%s] %s", venue.id, reason)
        fix_path = save_warning_fixture(fixtures_dir, venue, reason, raw_html)
        return (
            previous_records,
            VenueCrawlStatus(
                ok=False,
                count=len(previous_records),
                checked_at=checked_at,
                warning=reason,
                preserved_previous=bool(previous_records),
                fixture_path=fix_path,
            ),
        )

    deduped = deduplicate_raw(raw_items)
    relevant = [r for r in deduped if is_relevant_exhibition(r, today, keep_ended_days=keep_ended_days)]

    if not relevant:
        reason = (
            f"0 active/upcoming exhibitions extracted (raw={len(raw_items)}); "
            "possible HTML layout change or temporary closure"
        )
        logger.warning("[%s] %s", venue.id, reason)
        fix_path = save_warning_fixture(fixtures_dir, venue, reason, raw_html)
        # Keep non-expired previous records if available
        active_prev = [
            rec
            for rec in previous_records
            if not rec.end_date or rec.end_date >= (today - timedelta(days=keep_ended_days)).isoformat()
        ]
        return (
            active_prev,
            VenueCrawlStatus(
                ok=False,
                count=len(active_prev),
                checked_at=checked_at,
                warning=reason,
                preserved_previous=bool(active_prev),
                fixture_path=fix_path,
            ),
        )

    # Cap per-venue exhibitions to avoid runaway detail fetches if a page lists 50 archive items
    relevant = relevant[:max_items_per_venue]

    prev_by_id = {rec.id: rec for rec in previous_records}
    records: list[ExhibitionRecord] = []

    for raw in relevant:
        raw, ogp_url = enrich_from_detail_page(client, raw, venue)
        # Re-check relevance in case detail page supplied an expired end_date
        if not is_relevant_exhibition(raw, today, keep_ended_days=keep_ended_days):
            continue

        ex_id = raw.make_id()
        prev = prev_by_id.get(ex_id)

        if skip_media:
            rec = ExhibitionRecord(
                id=ex_id,
                venue_id=venue.id,
                title=raw.title.strip(),
                subtitle=raw.subtitle,
                start_date=raw.start_date,
                end_date=raw.end_date,
                date_text=raw.date_text,
                url=raw.url,
                flyer_url=raw.flyer_pdf_url or raw.image_url or ogp_url,
                image_source_type="pdf" if raw.flyer_pdf_url else ("image" if raw.image_url else ("ogp" if ogp_url else "none")),
                thumb_front=prev.thumb_front if prev else None,
                thumb_back=prev.thumb_back if prev else None,
                aspect_ratio=prev.aspect_ratio if prev else None,
                category=raw.category,
                fetched_at=checked_at,
            )
            records.append(rec)
            continue

        media = process_exhibition_media(
            client=client,
            ex_id=ex_id,
            thumbs_dir=thumbs_dir,
            flyer_pdf_url=raw.flyer_pdf_url,
            image_url=raw.image_url,
            ogp_url=ogp_url,
            referer=raw.url,
            existing_front=prev.thumb_front if prev else None,
            existing_back=prev.thumb_back if prev else None,
            existing_aspect=prev.aspect_ratio if prev else None,
            existing_source_url=prev.flyer_url if prev else None,
            existing_source_type=prev.image_source_type if prev else None,
            force=force_media,
        )

        rec = ExhibitionRecord(
            id=ex_id,
            venue_id=venue.id,
            title=raw.title.strip(),
            subtitle=raw.subtitle,
            start_date=raw.start_date,
            end_date=raw.end_date,
            date_text=raw.date_text,
            url=raw.url,
            flyer_url=media.source_url or raw.flyer_pdf_url,
            image_source_type=media.source_type,
            thumb_front=media.thumb_front,
            thumb_back=media.thumb_back,
            aspect_ratio=media.aspect_ratio,
            category=raw.category,
            fetched_at=checked_at,
        )
        records.append(rec)

    if not records:
        reason = "All extracted items expired after detail enrichment"
        fix_path = save_warning_fixture(fixtures_dir, venue, reason, raw_html)
        return (
            [],
            VenueCrawlStatus(
                ok=False,
                count=0,
                checked_at=checked_at,
                warning=reason,
                preserved_previous=False,
                fixture_path=fix_path,
            ),
        )

    return (
        records,
        VenueCrawlStatus(
            ok=True,
            count=len(records),
            checked_at=checked_at,
        ),
    )


def run_crawl(
    venues: list[Venue],
    parsers: dict[str, VenueParser],
    output_dir: Path,
    *,
    cache_dir: Path | None = None,
    fixtures_dir: Path | None = None,
    workers: int = 6,
    today: date | None = None,
    keep_ended_days: int = 14,
    skip_media: bool = False,
    force_media: bool = False,
    prune_orphan_thumbs: bool = False,
) -> CrawlDataset:
    """Execute crawl across `venues` and write `exhibitions.json` + `thumbs/*.webp` into `output_dir`."""
    ref_today = today or datetime.now(JST).date()
    output_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir = output_dir / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    resolved_cache = cache_dir or Path(".cache/artmap")
    resolved_fixtures = fixtures_dir or (resolved_cache / "fixtures")

    json_path = output_dir / "exhibitions.json"
    existing_by_venue = load_existing_dataset(json_path)

    client = HttpClient(cache_dir=resolved_cache)

    results_by_venue: dict[str, list[ExhibitionRecord]] = {}
    status_by_venue: dict[str, VenueCrawlStatus] = {}

    selected_ids = {v.id for v in venues}
    # Preserve records for venues NOT included in a partial `--venue` run
    for vid, prev_recs in existing_by_venue.items():
        if vid not in selected_ids:
            results_by_venue[vid] = prev_recs

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        future_map = {}
        for venue in venues:
            parser = parsers.get(venue.id)
            if not parser:
                status_by_venue[venue.id] = VenueCrawlStatus(
                    ok=False,
                    count=0,
                    checked_at=now_jst_iso(),
                    warning=f"No parser registered for venue '{venue.id}'",
                )
                continue
            fut = pool.submit(
                crawl_single_venue,
                venue,
                parser,
                client,
                thumbs_dir,
                resolved_fixtures,
                existing_by_venue.get(venue.id, []),
                today=ref_today,
                keep_ended_days=keep_ended_days,
                skip_media=skip_media,
                force_media=force_media,
            )
            future_map[fut] = venue

        for fut in as_completed(future_map):
            venue = future_map[fut]
            recs, st = fut.result()
            results_by_venue[venue.id] = recs
            status_by_venue[venue.id] = st
            logger.info(
                "[%s] %s (%d items)%s",
                venue.id,
                "OK" if st.ok else "WARN",
                st.count,
                f" - {st.warning}" if st.warning else "",
            )

    # Flatten exhibitions in deterministic order (venue order -> start_date -> title)
    all_exhibitions: list[ExhibitionRecord] = []
    for vid in sorted(results_by_venue.keys()):
        venue_recs = sorted(
            results_by_venue[vid],
            key=lambda r: (r.start_date or "9999-12-31", r.end_date or "9999-12-31", r.title),
        )
        all_exhibitions.extend(venue_recs)

    # Include full catalog of venues if available
    from crawler.venues import VENUES_BY_ID

    venue_dicts = [
        v.to_public_dict()
        for v in (VENUES_BY_ID.values() if VENUES_BY_ID else venues)
    ]

    dataset = CrawlDataset(
        version=1,
        generated_at=now_jst_iso(),
        venues=venue_dicts,
        exhibitions=all_exhibitions,
        venue_status=status_by_venue,
    )

    # Atomic write so Syncthing never observes a half-written JSON file
    tmp_json = output_dir / ".exhibitions.json.tmp"
    tmp_json.write_text(
        json.dumps(dataset.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp_json.replace(json_path)

    if prune_orphan_thumbs and not skip_media:
        referenced = set()
        for rec in all_exhibitions:
            if rec.thumb_front:
                referenced.add(Path(rec.thumb_front).name)
            if rec.thumb_back:
                referenced.add(Path(rec.thumb_back).name)
        for thumb_file in thumbs_dir.glob("*.webp"):
            if thumb_file.name not in referenced:
                thumb_file.unlink(missing_ok=True)

    return dataset
