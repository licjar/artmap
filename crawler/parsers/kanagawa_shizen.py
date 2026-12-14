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


class KanagawaShizenParser(VenueParser):
    venue_id = "kanagawa_shizen"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen: set[str] = set()

        for li in soup.select("li.p-exhibition-lists"):
            a = li.find("a", href=True)
            if not a:
                continue
            url = abs_url(final_url, a["href"])
            if not url or url in seen:
                continue
            seen.add(url)

            full_txt = clean_text(li.get_text(" "))
            cat = "特別展" if "特別展" in full_txt else ("ミニ企画展示" if "ミニ企画展示" in full_txt else "企画展")

            heading = li.find(["h2", "h3", "h4"]) or li.select_one("[class*='ttl'], [class*='title']")
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                tmp = re.sub(r"^(?:特別展|ミニ企画展示|企画展)\s*(?:開催中|予告|開催予定)?\s*", "", full_txt)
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
                    category=cat,
                    image_url=img_url,
                )
            )

        return items, html
