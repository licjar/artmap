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


class WasedaAizuParser(VenueParser):
    venue_id = "waseda_aizu"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/culture/aizu-museum/news/']"):
            url = abs_url(final_url, a.get("href"))
            if not url or url in seen:
                continue
            txt = clean_text(a.get_text(" "))
            if not txt or "図録" in txt or "休館" in txt or "会期未定" in txt:
                continue
            if not ("202" in txt or "展" in txt):
                continue
            seen.add(url)

            sd, ed, disp = parse_date_range(txt)
            title = re.sub(r"\s*20\d{2}年\d{1,2}月\d{1,2}日.*$", "", txt).strip()
            if not title:
                continue

            card = a.find_parent(["li", "article", "div"]) or a
            img_url = extract_img_url(card.find("img"), final_url)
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
