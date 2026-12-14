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


class NfajParser(VenueParser):
    venue_id = "nfaj"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/exhibition/']"):
            href = str(a.get("href") or "")
            url = abs_url(final_url, href)
            if not url or url.rstrip("/") == final_url.rstrip("/") or url in seen:
                continue

            txt = clean_text(a.get_text(" "))
            if not txt or "過去の展示" in txt:
                continue
            seen.add(url)

            cat = "常設展" if "常設展" in txt else ("企画展" if "企画展" in txt else None)
            heading = a.find(["h2", "h3", "h4"]) or a.select_one("[class*='title']")
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                tmp = re.sub(r"^(?:通年開催|開催中|開催予定|予告)?\s*(?:常設展|企画展)?\s*", "", txt)
                title = re.sub(r"\s*※.*$", "", tmp).strip()
                title = re.sub(r"\s*20\d{2}[年\./]\d{1,2}.*$", "", title).strip()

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
                    category=cat,
                    image_url=img_url,
                )
            )

        return items, html
