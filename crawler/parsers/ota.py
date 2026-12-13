from __future__ import annotations

import logging

from bs4 import BeautifulSoup, Tag

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_detail_dates,
    extract_img_url,
    find_flyer_pdf_url,
    find_main_visual_image,
    find_ogp_image,
    is_bad_image_url,
    make_soup,
)

logger = logging.getLogger(__name__)


class OtaParser(VenueParser):
    venue_id = "ota"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        primary_html, list_final_url = client.get_html(venue.list_url)
        items_by_key: dict[str, RawExhibition] = {}

        def _upsert(raw: RawExhibition) -> None:
            key = f"{raw.url.split('#')[0].rstrip('/')}::{raw.title}"
            prev = items_by_key.get(key)
            if not prev:
                items_by_key[key] = raw
                return
            if not prev.start_date and raw.start_date:
                prev.start_date = raw.start_date
                prev.end_date = raw.end_date
            if not prev.date_text and raw.date_text:
                prev.date_text = raw.date_text
            if not prev.image_url and raw.image_url:
                prev.image_url = raw.image_url
            if not prev.flyer_pdf_url and raw.flyer_pdf_url:
                prev.flyer_pdf_url = raw.flyer_pdf_url

        # 1. Fetch annual schedule (/exhibition/schedule -> /schedule/), Ota's canonical current+upcoming list
        schedule_url = abs_url(venue.site_url, "/exhibition/schedule")
        if schedule_url:
            try:
                sched_html, sched_final_url = client.get_html(schedule_url, referer=venue.list_url)
                primary_html = sched_html
                for raw in self._parse_wp_columns(
                    make_soup(sched_html),
                    sched_final_url,
                    venue,
                    container_selector="div.content",
                ):
                    _upsert(raw)
            except Exception as exc:
                logger.debug("[ota] schedule fetch failed (%s): %s", schedule_url, exc)

        # 2. Fetch top page (venue.site_url), which features "開催中の展覧会" and "次回の展覧会"
        try:
            top_html, top_final_url = client.get_html(venue.site_url, referer=venue.list_url)
            for raw in self._parse_top_page(make_soup(top_html), top_final_url, venue):
                _upsert(raw)
        except Exception as exc:
            logger.debug("[ota] top page fetch failed (%s): %s", venue.site_url, exc)

        # 3. If /exhibition itself renders a single exhibition page that is NOT an ancient archive page, include it
        single = self._parse_single_exhibition_page(make_soup(primary_html) if not items_by_key else make_soup(client.get_html(venue.list_url)[0]), list_final_url, venue)
        if single and (not single.end_date or single.end_date >= "2025-01-01"):
            _upsert(single)

        return list(items_by_key.values()), primary_html

    def _parse_wp_columns(
        self,
        soup: BeautifulSoup,
        page_url: str,
        venue: Venue,
        *,
        container_selector: str,
    ) -> list[RawExhibition]:
        root = soup.select_one(container_selector) or soup.body or soup
        results: list[RawExhibition] = []
        for cols in root.select("div.wp-block-columns"):
            # Skip nested column wrappers if an outer columns block wraps inner ones
            if cols.find("div", class_="wp-block-columns"):
                continue
            raw = self._extract_from_columns_block(cols, page_url, venue)
            if raw:
                results.append(raw)
        return results

    def _parse_top_page(
        self,
        soup: BeautifulSoup,
        page_url: str,
        venue: Venue,
    ) -> list[RawExhibition]:
        root = soup.select_one("div.leftBox") or soup.find(id="main") or soup
        results: list[RawExhibition] = []
        for h2 in root.find_all("h2"):
            sec_title = clean_text(h2.get_text(" "))
            if not any(k in sec_title for k in ("開催中", "次回", "開催予定")):
                continue
            for sib in h2.find_next_siblings():
                if isinstance(sib, Tag) and sib.name == "h2":
                    break
                if isinstance(sib, Tag) and "wp-block-columns" in (sib.get("class") or []):
                    raw = self._extract_from_columns_block(sib, page_url, venue)
                    if raw:
                        results.append(raw)
        return results

    def _extract_from_columns_block(
        self,
        cols: Tag,
        page_url: str,
        venue: Venue,
    ) -> RawExhibition | None:
        h3 = cols.find(["h3", "h4"])
        if not h3:
            return None
        title = clean_text(h3.get_text(" "))
        if not title:
            return None

        link = h3.find("a", href=True) or cols.select_one("figure a[href]")
        href = str(link.get("href") or "") if link else ""
        url = abs_url(page_url, href) or page_url
        skip_detail = url.rstrip("/") == page_url.rstrip("/")

        start_date: str | None = None
        end_date: str | None = None
        date_text: str | None = None
        for p in cols.find_all("p"):
            txt = clean_text(p.get_text(" "))
            if not txt or txt.startswith(("前期", "後期")):
                continue
            sd, ed, disp = parse_date_range(txt)
            if sd:
                start_date, end_date, date_text = sd, ed, disp
                break

        img = cols.select_one("figure img") or cols.find("img")
        img_url = extract_img_url(img, page_url)
        if is_bad_image_url(img_url):
            img_url = None

        return RawExhibition(
            venue_id=venue.id,
            title=title,
            url=url,
            start_date=start_date,
            end_date=end_date,
            date_text=date_text,
            image_url=img_url,
            skip_detail_fetch=skip_detail,
        )

    def _parse_single_exhibition_page(
        self,
        soup: BeautifulSoup,
        page_url: str,
        venue: Venue,
    ) -> RawExhibition | None:
        content = soup.select_one("div.content") or soup.find("main")
        if not content:
            return None
        h1 = content.find("h1")
        if not h1:
            return None
        title = clean_text(h1.get_text(" "))
        if not title or title in ("年間スケジュール", "過去の展覧会", "展覧会", "トップ"):
            return None

        sd, ed, disp = extract_detail_dates(content)
        flyer_pdf = find_flyer_pdf_url(content, page_url)
        img_url = find_main_visual_image(content, page_url) or find_ogp_image(soup, page_url)

        return RawExhibition(
            venue_id=venue.id,
            title=title,
            url=page_url,
            start_date=sd,
            end_date=ed,
            date_text=disp,
            flyer_pdf_url=flyer_pdf,
            image_url=img_url,
            skip_detail_fetch=True,
        )
