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


class SetagayaParser(VenueParser):
    venue_id = "setagaya"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for a in soup.select("a[href*='detail.php?id=']"):
            url = abs_url(final_url, a.get("href"))
            if not url:
                continue
            txt = clean_text(a.get_text(" "))
            if txt.startswith("終了 "):
                continue

            sd, ed, disp = parse_date_range(txt)
            # Strip prefix labels + date expression to isolate title
            title_el = a.find(["h2", "h3", "h4"]) or a.select_one(".title, .ttl")
            if title_el:
                title = clean_text(title_el.get_text(" "))
            else:
                title = re.sub(
                    r"^.*?(?:20\d{2}\.\d{1,2}\.\d{1,2})\s*-\s*(?:20\d{2}\.)?\d{1,2}\.\d{1,2}\s*",
                    "",
                    txt,
                ).strip()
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
