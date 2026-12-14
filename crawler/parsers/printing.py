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


class PrintingParser(VenueParser):
    venue_id = "printing"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for li in soup.select("li.cPanel_c_list_li"):
            full_txt = clean_text(li.get_text(" "))
            if "開催終了" in full_txt:
                continue
            a = li.find("a", href=True)
            if not a:
                continue
            url = abs_url(final_url, a["href"])
            if not url:
                continue

            h3 = li.select_one("h3.cPanel_c_info_ttl, h3, h4")
            title = clean_text(h3.get_text(" ")) if h3 else ""
            if not title:
                continue

            sd, ed, disp = parse_date_range(full_txt)
            img_url = extract_img_url(li.find("img"), final_url)
            if is_bad_image_url(img_url):
                img_url = None

            cat = "P&Pギャラリー" if "P&Pギャラリー" in full_txt else ("企画展" if "企画展" in full_txt else None)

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
