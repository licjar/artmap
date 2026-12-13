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


class TobikanParser(VenueParser):
    venue_id = "tobikan"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for a in soup.select("a.exhibition-item"):
            url = abs_url(final_url, a.get("href"))
            if not url:
                continue
            title_el = a.select_one("p.-title") or a.find(["h2", "h3", "h4"])
            title = clean_text(title_el.get_text(" ")) if title_el else clean_text(a.get_text(" "))
            if not title:
                continue

            period_el = a.select_one("p.-period")
            period_txt = clean_text(period_el.get_text(" ")) if period_el else clean_text(a.get_text(" "))
            sd, ed, disp = parse_date_range(period_txt)

            cat_el = a.select_one("p.-category")
            cat = clean_text(cat_el.get_text(" ")) if cat_el else None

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
                    category=cat,
                    image_url=img_url,
                )
            )

        return items, html
