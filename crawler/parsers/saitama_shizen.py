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


class SaitamaShizenParser(VenueParser):
    venue_id = "saitama_shizen"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []

        for box in soup.select("div.LeftBox, div.CenterBox, div.RightBox"):
            txt = clean_text(box.get_text(" "))
            if not txt or not ("企画展" in txt or "特別展" in txt):
                continue

            sd, ed, disp = parse_date_range(txt)
            if not sd:
                continue
            title = re.sub(
                r"^20\d{2}\.\d{1,2}\.\d{1,2}\s*[～〜\-－—–]\s*(?:20\d{2}\.)?\d{1,2}\.\d{1,2}\s*",
                "",
                txt,
            ).strip()
            if not title:
                continue

            a = box.find("a", href=True)
            url = abs_url(final_url, a["href"]) if a else final_url
            img_url = extract_img_url(box.find("img"), final_url)
            if is_bad_image_url(img_url):
                img_url = None

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=url or final_url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    image_url=img_url,
                    skip_detail_fetch=(a is None),
                )
            )

        return items, html
