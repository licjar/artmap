from __future__ import annotations

import re

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_img_url,
    find_ogp_image,
    is_bad_image_url,
    make_soup,
)


class JsfParser(VenueParser):
    venue_id = "jsf"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/event/']"):
            href = str(a.get("href") or "")
            if "#" in href:
                continue
            url = abs_url(final_url, href)
            if not url or url in seen:
                continue

            txt = clean_text(a.get_text(" "))
            if not txt or "終了" in txt:
                continue
            if not any(k in txt for k in ("展", "特別企画", "企画展")):
                continue
            seen.add(url)

            sd, ed, disp = parse_date_range(txt)
            title = re.sub(r"^20\d{2}年\d{1,2}月(?:\d{1,2}日)?(?:開催)?\s*(?:イベント)?\s*", "", txt).strip()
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

        if not items:
            ogp = find_ogp_image(soup, final_url)
            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title="科学技術館 常設展示（2〜5階 参加体験型展示）",
                    url="https://www.jsf.or.jp/exhibit/floor/index.html",
                    date_text="通年開催",
                    category="常設展",
                    image_url=ogp,
                )
            )

        return items, html
