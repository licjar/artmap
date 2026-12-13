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


class SompoParser(VenueParser):
    venue_id = "sompo"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for a in soup.select("a[href*='/exhibitions/20']"):
            url = abs_url(final_url, a.get("href"))
            if not url or url in seen_urls:
                continue

            container = a.parent
            for _ in range(4):
                if container is None:
                    break
                cls = " ".join(container.get("class") or [])
                if "inner" in cls or "item" in cls or "next" in cls:
                    break
                container = container.parent

            box = container or a.parent or a
            heading = box.find(["h2", "h3", "h4"]) or box.select_one("[class*='title']")
            ctx_text = clean_text(box.get_text(" "))
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                title = ""
            if not title or title in ("開催中の展覧会", "次回の展覧会"):
                tmp = re.sub(r"^(?:開催中の展覧会|次回の展覧会)\s*", "", ctx_text)
                title = re.sub(r"\s*20\d{2}\.\d{1,2}\.\d{1,2}.*$", "", tmp).strip()

            if not title:
                continue

            seen_urls.add(url)
            sd, ed, disp = parse_date_range(ctx_text)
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
