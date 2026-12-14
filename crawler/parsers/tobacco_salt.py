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


class TobaccoSaltParser(VenueParser):
    venue_id = "tobacco_salt"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/exhibition/20']"):
            url = abs_url(final_url, a.get("href"))
            if not url or url in seen:
                continue

            box = a.parent
            for _ in range(4):
                if box is None:
                    break
                txt = clean_text(box.get_text(" "))
                if "202" in txt and len(txt) > 30:
                    break
                box = box.parent
            if box is None:
                continue

            seen.add(url)
            ctx = clean_text(box.get_text(" "))
            sd, ed, disp = parse_date_range(ctx)

            heading = box.find(["h2", "h3", "h4"]) or box.select_one(".ttl, .title")
            title = clean_text(heading.get_text(" ")) if heading else ""
            if not title or "特別展" in title and len(title) < 10:
                m = re.search(r"日\s*[\)）]\s*(.+?)(?:\s+[ぁ-んァ-ヶ一-龠]{6,}|$)", ctx)
                title = clean_text(m.group(1)) if m else title

            if not title:
                continue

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
                    category="特別展",
                    image_url=img_url,
                )
            )

        return items, html
