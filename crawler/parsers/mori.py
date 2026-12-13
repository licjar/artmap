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


class MoriParser(VenueParser):
    venue_id = "mori"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for card in soup.select(".exhibitionsList a[href]"):
            href = str(card.get("href") or "")
            if not href or "past/" in href or "tours/" in href:
                continue
            url = abs_url(final_url, href)
            if not url:
                continue

            title_el = card.select_one(".exhibitions-title, .thumbnailList-title, h2, h3")
            title = clean_text(title_el.get_text(" ")) if title_el else ""
            if not title:
                continue

            date_el = card.select_one(".exhibitions-date, .thumbnailList-date")
            date_raw = clean_text(date_el.get_text(" ")) if date_el else clean_text(card.get_text(" "))
            sd, ed, disp = parse_date_range(date_raw)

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
