from __future__ import annotations

import re

from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_img_url,
    is_bad_image_url,
    make_soup,
)


class MeijiUnivParser(VenueParser):
    venue_id = "meiji_univ"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/museum/']"):
            href = str(a.get("href") or "")
            if href.lower().endswith(".pdf"):
                continue
            url = abs_url(final_url, href)
            if not url or url in seen:
                continue

            txt = clean_text(a.get_text(" "))
            if not txt or not any(k in txt for k in ("特別展", "企画展", "コレクション", "コラム展")):
                continue
            seen.add(url)

            title = re.sub(r"開催のお知らせ$", "", txt).strip()
            img_url = extract_img_url(a.find("img"), final_url)
            if is_bad_image_url(img_url):
                img_url = None

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=url,
                    image_url=img_url,
                )
            )

        return items, html
