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


class PolaParser(VenueParser):
    venue_id = "pola"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for art in soup.select("article.post"):
            a = art.find("a", href=True)
            if not a:
                continue
            href = str(a["href"])
            if "/exhibition/20" not in href:
                continue
            url = abs_url(final_url, href)
            if not url:
                continue

            heading = art.find(["h2", "h3", "h4"]) or art.select_one("[class*='title'], [class*='ttl']")
            full_txt = clean_text(art.get_text(" "))
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                tmp = re.sub(r"^(?:企画展|コレクション展|HIRAKU Project)\s*", "", full_txt)
                title = re.sub(r"\s*会期[:：].*$", "", tmp).strip()

            if not title:
                continue

            sd, ed, disp = parse_date_range(full_txt)
            img_url = extract_img_url(art.find("img"), final_url)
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
