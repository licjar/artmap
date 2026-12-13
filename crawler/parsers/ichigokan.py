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


class IchigokanParser(VenueParser):
    venue_id = "ichigokan"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = str(a["href"])
            if "/ex_sp/" not in href and "/exhibition/" not in href:
                continue
            url = abs_url(final_url, href)
            if not url or url.rstrip("/") == final_url.rstrip("/") or url in seen_urls:
                continue

            # Climb to exhibition section container
            container = a.parent
            for _ in range(4):
                if container is None:
                    break
                txt = clean_text(container.get_text(" "))
                if re.search(r"20\d{2}[\.年/]\d{1,2}", txt) and len(txt) < 500:
                    break
                container = container.parent

            if container is None:
                continue

            heading = container.find(["h2", "h3", "h4"]) or container.select_one(".title, .ttl")
            ctx_text = clean_text(container.get_text(" "))
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                title = ""
            if not title or title in ("開催中の展覧会", "次回の展覧会"):
                # Remove labels and dates from ctx_text
                tmp = re.sub(r"^(?:開催中の展覧会|次回の展覧会)\s*", "", ctx_text)
                tmp = re.sub(r"20\d{2}\.\d{1,2}\.\d{1,2}.*$", "", tmp).strip()
                title = tmp

            if not title or len(title) < 2:
                continue

            seen_urls.add(url)
            sd, ed, disp = parse_date_range(ctx_text)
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
                    image_url=img_url,
                )
            )

        return items, html
