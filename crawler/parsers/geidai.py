from __future__ import annotations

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


class GeidaiParser(VenueParser):
    venue_id = "geidai"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for block in soup.select("span.exhibit_block"):
            a = block.find_parent("a", href=True)
            if not a:
                continue
            url = abs_url(final_url, a["href"])
            if not url:
                continue
            title_el = block.select_one("span.title")
            title = clean_text(title_el.get_text(" ")) if title_el else ""
            if not title:
                continue

            full_text = clean_text(a.get_text(" "))
            sd, ed, disp = parse_date_range(full_text)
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
