from __future__ import annotations

import logging
import re

from bs4 import BeautifulSoup

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_img_url,
    is_bad_image_url,
    make_soup,
)

logger = logging.getLogger(__name__)


def _normalize_yamatane_date(raw: str | None) -> str | None:
    if not raw:
        return None
    # Yamatane uses double hyphens e.g. "2026.12.12 [土] --2027.3.7 [日]"
    return re.sub(r"-{2,}", " - ", raw)


class YamataneParser(VenueParser):
    venue_id = "yamatane"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        primary_html, primary_url = client.get_html(venue.list_url)
        primary_soup = make_soup(primary_html)

        items_by_key: dict[str, RawExhibition] = {}

        def _upsert(raw: RawExhibition) -> None:
            key = f"{raw.url.split('#')[0]}::{raw.title}"
            existing = items_by_key.get(key)
            if not existing:
                items_by_key[key] = raw
                return
            if not existing.start_date and raw.start_date:
                existing.start_date = raw.start_date
                existing.end_date = raw.end_date
            if not existing.date_text and raw.date_text:
                existing.date_text = raw.date_text
            if not existing.subtitle and raw.subtitle:
                existing.subtitle = raw.subtitle
            if not existing.category and raw.category:
                existing.category = raw.category
            if not existing.image_url and raw.image_url:
                existing.image_url = raw.image_url

        # 1. Parse annual schedule page (/exhibitions/schedule.html), which holds all current & upcoming shows
        schedule_url = abs_url(venue.site_url, "/exhibitions/schedule.html")
        if schedule_url:
            try:
                sched_html, sched_final_url = client.get_html(schedule_url, referer=venue.list_url)
                sched_soup = make_soup(sched_html)
                for raw in self._parse_schedule_dl(sched_soup, sched_final_url, venue):
                    _upsert(raw)
                for raw in self._parse_cards(sched_soup, sched_final_url, venue, include_past=False):
                    _upsert(raw)
            except Exception as exc:
                logger.debug("[yamatane] schedule fetch failed (%s): %s", schedule_url, exc)

        # 2. Parse cards on top page (current hero + upcoming cards + mega-menu cards)
        try:
            top_html, top_final_url = client.get_html(venue.site_url, referer=venue.list_url)
            top_soup = make_soup(top_html)
            for raw in self._parse_cards(top_soup, top_final_url, venue, include_past=False):
                _upsert(raw)
        except Exception as exc:
            logger.debug("[yamatane] top fetch failed (%s): %s", venue.site_url, exc)

        # 3. Parse non-past cards (plus recently-ended top archive cards with explicit dates) from primary_html
        for raw in self._parse_cards(primary_soup, primary_url, venue, include_past=False):
            _upsert(raw)
        for raw in self._parse_cards(primary_soup, primary_url, venue, include_past=True)[:3]:
            if raw.start_date and raw.end_date:
                _upsert(raw)

        return list(items_by_key.values()), primary_html

    def _parse_schedule_dl(
        self,
        soup: BeautifulSoup,
        base_url: str,
        venue: Venue,
    ) -> list[RawExhibition]:
        results: list[RawExhibition] = []
        for dl in soup.select("dl.o-description-list"):
            for dt in dl.find_all("dt", recursive=False):
                dd = dt.find_next_sibling("dd")
                if not dd:
                    continue

                term_el = dt.select_one(".c-label-term") or dt.select_one(".o-card-exhibition__date") or dt
                date_raw = _normalize_yamatane_date(clean_text(term_el.get_text(" ")))
                start_date, end_date, date_text = parse_date_range(date_raw)

                title_link = dd.select_one("a.o-card-exhibition__title") or dd.find("a", href=True)
                title_el = title_link or dd.select_one(".o-card-exhibition__title")
                title = clean_text(title_el.get_text(" ")) if title_el else ""
                if not title:
                    continue

                href = str(title_link.get("href") or "") if title_link else ""
                url = abs_url(base_url, href) or base_url
                skip_detail = url == base_url

                before_el = dd.select_one(".o-card-exhibition__title-before")
                category = clean_text(before_el.get_text(" ")).strip("【】[] ") if before_el else None

                after_el = dd.select_one(".o-card-exhibition__title-after")
                subtitle = clean_text(after_el.get_text(" ")) if after_el else None

                results.append(
                    RawExhibition(
                        venue_id=venue.id,
                        title=title,
                        url=url,
                        start_date=start_date,
                        end_date=end_date,
                        date_text=date_text,
                        subtitle=subtitle or None,
                        category=category or None,
                        skip_detail_fetch=skip_detail,
                    )
                )
        return results

    def _parse_cards(
        self,
        soup: BeautifulSoup,
        base_url: str,
        venue: Venue,
        *,
        include_past: bool,
    ) -> list[RawExhibition]:
        results: list[RawExhibition] = []
        for card in soup.select("article.o-card-exhibition"):
            label_el = card.select_one(".o-card-exhibition__label")
            label_text = clean_text(label_el.get_text(" ")) if label_el else ""
            if not include_past and "過去" in label_text:
                continue

            title_link = card.select_one("a.o-card-exhibition__title[href]") or card.find("a", href=True)
            title_el = card.select_one(".o-card-exhibition__title") or title_link
            title = clean_text(title_el.get_text(" ")) if title_el else ""
            if not title or title == "詳細を見る":
                continue

            url = abs_url(base_url, str(title_link.get("href") or "")) if title_link else None
            if not url:
                continue

            date_el = card.select_one(".o-card-exhibition__date")
            date_raw = _normalize_yamatane_date(clean_text(date_el.get_text(" "))) if date_el else None
            start_date, end_date, date_text = parse_date_range(date_raw)

            before_el = card.select_one(".o-card-exhibition__title-before")
            category = clean_text(before_el.get_text(" ")).strip("【】[] ") if before_el else None

            after_el = card.select_one(".o-card-exhibition__title-after")
            subtitle = clean_text(after_el.get_text(" ")) if after_el else None

            img_el = card.select_one("a.o-card-exhibition__image img") or card.find("img")
            img_url = extract_img_url(img_el, base_url)
            if is_bad_image_url(img_url):
                img_url = None

            results.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=url,
                    start_date=start_date,
                    end_date=end_date,
                    date_text=date_text,
                    subtitle=subtitle or None,
                    category=category or None,
                    image_url=img_url,
                )
            )
        return results
