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


class YokosukaParser(VenueParser):
    venue_id = "yokosuka"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for a in soup.select("a.Exhibitionblock__box"):
            url = abs_url(final_url, a.get("href"))
            if not url:
                continue

            heading = a.find(["h3", "h4", "h2"]) or a.select_one("[class*='ttl'], [class*='title']")
            full_txt = clean_text(a.get_text(" "))
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                tmp = re.sub(r"^(?:企画展|所蔵品展|谷内六郎館)\s*", "", full_txt)
                title = re.sub(r"\s*20\d{2}年\d{1,2}月\d{1,2}日.*$", "", tmp).strip()

            if not title:
                continue

            sd, ed, disp = parse_date_range(full_txt)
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
