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


class SenokuParser(VenueParser):
    venue_id = "senoku"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,
            "https://sen-oku.or.jp/program_t/",
        ]
        items: list[RawExhibition] = []
        primary_html = ""

        for idx, page_url in enumerate(urls):
            try:
                html, final_url = client.get_html(page_url)
            except Exception:
                if idx == 0:
                    raise
                continue
            if idx == 0:
                primary_html = html

            soup = make_soup(html)
            for a in soup.select("a.panel--program, a[href*='/program/t_']"):
                href = str(a.get("href") or "")
                # Ensure Tokyo branch only (`/program/t_` rather than Kyoto `/program/k_`)
                if "/program/k_" in href:
                    continue
                url = abs_url(final_url, href)
                if not url:
                    continue

                heading = a.find(["h2", "h3", "h4"]) or a.select_one("[class*='ttl'], [class*='title']")
                raw_txt = clean_text(a.get_text(" "))
                if heading:
                    title = clean_text(heading.get_text(" "))
                else:
                    # Strip leading category & trailing dates
                    title = re.sub(r"20\d{2}\.\d{1,2}\.\d{1,2}.*$", "", raw_txt).strip()
                    for prefix in ("特別展 ", "企画展 "):
                        if title.startswith(prefix):
                            title = title[len(prefix) :].strip()

                if not title:
                    continue

                # Sen-oku formats dates as "2026.11.03 火・祝 2026.12.13 日" (space separated)
                dates = re.findall(r"(20\d{2}\.\d{1,2}\.\d{1,2})", raw_txt)
                if len(dates) >= 2:
                    sd, ed, disp = parse_date_range(f"{dates[0]} - {dates[-1]}")
                else:
                    sd, ed, disp = parse_date_range(raw_txt)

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

        return items, primary_html
