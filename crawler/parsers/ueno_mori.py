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


class UenoMoriParser(VenueParser):
    venue_id = "ueno_mori"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for a in soup.find_all("a", href=True):
            href = str(a["href"])
            if "article.cgi?id=" not in href:
                continue
            url = abs_url(final_url, href)
            if not url:
                continue
            heading = a.find(["h3", "h4", "h2"])
            if not heading:
                continue
            title = clean_text(heading.get_text(" "))
            if not title:
                continue

            block_text = clean_text(a.get_text(" "))
            sd, ed, disp = parse_date_range(block_text)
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
