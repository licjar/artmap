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


class ChibaPrefParser(VenueParser):
    venue_id = "chiba_pref"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for li in soup.select("li.item"):
            a = li.find("a", href=True)
            if not a:
                continue
            href = str(a["href"])
            if "/ART/exhibition/events/" not in href:
                continue
            url = abs_url(final_url, href)
            if not url:
                continue

            heading = li.find(["h2", "h3", "h4"]) or li.select_one("[class*='title'], [class*='ttl']")
            full_txt = clean_text(li.get_text(" "))
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                tmp = re.sub(r"^(?:開催中|開催予定|予告)?\s*(?:展覧会)?\s*(?:企画展|コレクション展)?\s*", "", full_txt)
                title = re.sub(r"\s*20\d{2}年\d{1,2}月\d{1,2}日.*$", "", tmp).strip()

            if not title:
                continue

            sd, ed, disp = parse_date_range(full_txt)
            img_url = extract_img_url(li.find("img"), final_url)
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
