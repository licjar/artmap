from __future__ import annotations

import re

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


class IntermediathequeParser(VenueParser):
    venue_id = "intermediatheque"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/ja/schedule/view/id/']"):
            url = abs_url(final_url, a.get("href"))
            if not url or url in seen:
                continue

            raw_txt = clean_text(a.get_text(" ").replace("\ufeff", ""))
            if not raw_txt:
                continue
            # Exclude off-site mobile exhibitions and single-day talks/seminars
            if any(skip in raw_txt for skip in ("【館外】", "研究会", "関連イベント", "講演会")):
                continue
            seen.add(url)

            sd, ed, disp = parse_date_range(raw_txt)
            title = re.sub(r"^【予告】\s*", "", raw_txt)
            title = re.sub(r"\s*20\d{2}\.\d{1,2}\.\d{1,2}.*$", "", title).strip()
            if not title:
                continue

            img_url = extract_img_url(a.find("img"), final_url)
            if is_bad_image_url(img_url):
                img_url = None

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    image_url=img_url,
                )
            )

        return items, html
