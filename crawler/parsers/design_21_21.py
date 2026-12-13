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


class Design2121Parser(VenueParser):
    venue_id = "design_21_21"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for summary in soup.select("div.summaryArea"):
            a = summary.find("a", href=True)
            if not a:
                continue
            href = str(a["href"])
            if "/tour/" in href:
                continue
            url = abs_url(final_url, href)
            if not url:
                continue
            heading = summary.find(["h4", "h3", "h2"]) or a
            title = clean_text(heading.get_text(" "))
            if not title:
                continue

            box = summary.find_parent(class_="clmBox") or summary
            sd, ed, disp = parse_date_range(clean_text(box.get_text(" ")))
            img_url = extract_img_url(box.find("img"), final_url)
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
