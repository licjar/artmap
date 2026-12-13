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


class NactParser(VenueParser):
    venue_id = "nact"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for container in soup.select(".exhi a[href]"):
            url = abs_url(final_url, container.get("href"))
            if not url:
                continue
            h2 = container.find(["h2", "h3"])
            if not h2:
                continue
            title = clean_text(h2.get_text(" "))
            if not title:
                continue

            date_el = container.select_one("p.ex_date")
            date_raw = clean_text(date_el.get_text(" ")) if date_el else clean_text(container.get_text(" "))
            sd, ed, disp = parse_date_range(date_raw)

            img_url = extract_img_url(container.find("img"), final_url)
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
                    category="企画展",
                    image_url=img_url,
                )
            )

        return items, html
