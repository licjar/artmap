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

_TRAILING_EN_DATE_RE = re.compile(
    r"\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}.*$",
    re.IGNORECASE,
)


class ShotoParser(VenueParser):
    venue_id = "shoto"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        primary_html, current_url = client.get_html(venue.list_url)
        items = self._extract_boxes(make_soup(primary_html), current_url, venue)

        future_url = abs_url(venue.site_url, "/exhibitions_future/")
        if future_url and future_url.rstrip("/") != current_url.rstrip("/"):
            try:
                future_html, future_final_url = client.get_html(future_url, referer=current_url)
                items.extend(self._extract_boxes(make_soup(future_html), future_final_url, venue))
            except Exception as exc:
                logger.debug("[shoto] future page fetch failed (%s): %s", future_url, exc)

        return items, primary_html

    def _extract_boxes(
        self,
        soup: BeautifulSoup,
        page_url: str,
        venue: Venue,
    ) -> list[RawExhibition]:
        results: list[RawExhibition] = []
        root = soup.find("main") or soup
        for box in root.select("div.exh_list_3col div.box, div.exh_list div.box"):
            link = box.find("a", href=True)
            if not link:
                continue
            url = abs_url(page_url, str(link.get("href") or ""))
            if not url:
                continue

            heading = box.find(["h4", "h3"])
            title = clean_text(heading.get_text(" ")) if heading else ""
            if not title:
                continue

            date_el = box.select_one("p.date")
            raw_date = clean_text(date_el.get_text(" ")) if date_el else ""
            raw_date = re.sub(r"^会期\s*[:：]?\s*", "", raw_date)
            raw_date_jp = _TRAILING_EN_DATE_RE.sub("", raw_date).strip() or raw_date
            start_date, end_date, date_text = parse_date_range(raw_date_jp)

            img_el = box.select_one("div.image img") or box.find("img")
            img_url = extract_img_url(img_el, page_url)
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
                    image_url=img_url,
                )
            )
        return results
