from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    find_flyer_pdf_url,
    find_main_visual_image,
    find_ogp_image,
    make_soup,
)

JST = timezone(timedelta(hours=9))


class RailwayMuseumParser(VenueParser):
    venue_id = "railway_museum"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        today_iso = datetime.now(JST).date().isoformat()

        for h3 in soup.select("h3.square"):
            raw_h3 = clean_text(h3.get_text(" "))
            if not raw_h3:
                continue
            sd, ed, disp = parse_date_range(raw_h3)
            title = re.sub(r"\s*20\d{2}年\d{1,2}月\d{1,2}日.*$", "", raw_h3).strip()
            if not title:
                continue

            if ed and ed < (date.fromisoformat(today_iso) - timedelta(days=14)).isoformat():
                continue

            flyer_pdf = find_flyer_pdf_url(soup, final_url)
            img_url = find_main_visual_image(soup, final_url) or find_ogp_image(soup, final_url)
            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=final_url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    category="企画展",
                    flyer_pdf_url=flyer_pdf,
                    image_url=img_url,
                    skip_detail_fetch=True,
                )
            )

        if not items:
            # Between seasonal special exhibitions, represent the main permanent exhibition
            top_html, top_url = client.get_html(venue.site_url)
            top_soup = make_soup(top_html)
            img_url = find_ogp_image(top_soup, top_url) or find_main_visual_image(top_soup, top_url)
            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title="鉄道博物館 常設展示（車両・歴史・仕事・科学・未来ステーション）",
                    url=top_url,
                    date_text="通年開催",
                    category="常設展",
                    image_url=img_url,
                    skip_detail_fetch=True,
                )
            )

        return items, html
