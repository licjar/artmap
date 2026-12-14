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


class RekihakuParser(VenueParser):
    venue_id = "rekihaku"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='_exhibitions_'], li.slider02__item a[href]"):
            href = str(a.get("href") or "")
            if any(skip in href for skip in ("_kouen_", "_forum_", "_kansatsu_")):
                continue
            url = abs_url(final_url, href)
            if not url or url in seen:
                continue

            card = a.find_parent("li") or a
            full_txt = clean_text(card.get_text(" "))
            if not full_txt:
                continue
            seen.add(url)

            cat: str | None = None
            for cand in ("企画展示", "特集展示", "特別企画"):
                if cand in full_txt:
                    cat = cand
                    break

            heading = card.find(["h2", "h3", "h4"]) or card.select_one("[class*='ttl'], [class*='title']")
            if heading:
                title = clean_text(heading.get_text(" "))
            else:
                tmp = re.sub(r"^(?:企画展示|特集展示|植物苑特別企画)\s*", "", full_txt)
                title = re.sub(r"\s*(?:開催期間|開催日)\s*20\d{2}年.*$", "", tmp).strip()

            if not title:
                continue

            sd, ed, disp = parse_date_range(full_txt)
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
                    category=cat,
                    image_url=img_url,
                )
            )

        return items, html
