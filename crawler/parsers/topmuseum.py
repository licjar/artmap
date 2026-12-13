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


class TopMuseumParser(VenueParser):
    venue_id = "topmuseum"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for a in soup.select("a[href*='/exhibition/']"):
            href = str(a.get("href") or "")
            url = abs_url(final_url, href)
            if not url or not re.search(r"/exhibition/\d+/?$", url):
                continue

            txt = clean_text(a.get_text(" "))
            if not txt:
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)

            heading = a.find(["h2", "h3", "h4"]) or a.select_one("[class*='title'], [class*='ttl']")
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                title = re.sub(r"\s*(?:3F|2F|B1F|1F)?\s*展示室.*$", "", txt).strip()
                title = re.sub(r"\s*20\d{2}\.\d{1,2}\.\d{1,2}.*$", "", title).strip()

            if not title:
                continue

            sd, ed, disp = parse_date_range(txt)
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
