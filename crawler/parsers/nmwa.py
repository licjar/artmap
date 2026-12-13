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


class NmwaParser(VenueParser):
    venue_id = "nmwa"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,
            "https://www.nmwa.go.jp/jp/exhibitions/upcoming.html",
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
            for li in soup.select("li.nmwa-exhibition-item"):
                a = li.find("a", href=True)
                url = abs_url(final_url, a["href"]) if a else None
                if not url or "e-tix.jp" in url:
                    continue

                heading = li.find(["h2", "h3", "h4"]) or li.select_one("[class*='title']")
                if heading:
                    title = clean_text(heading.get_text(" "))
                else:
                    title = clean_text(li.get_text(" "))
                for noise in ("開催中", "開催予定", "企画展", "小企画展"):
                    if title.startswith(noise + " "):
                        title = title[len(noise) :].strip()
                if not title:
                    continue

                text = clean_text(li.get_text(" "))
                sd, ed, disp = parse_date_range(text)
                img_url = extract_img_url(li.find("img"), final_url)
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
                        category="企画展",
                        image_url=img_url,
                    )
                )

        return items, primary_html
