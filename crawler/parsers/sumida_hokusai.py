from __future__ import annotations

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


class SumidaHokusaiParser(VenueParser):
    venue_id = "sumida_hokusai"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,
            "https://hokusai-museum.jp/modules/Exhibition/exhibitions/next",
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
            for h2 in soup.select("h2.exhibition-title"):
                title = clean_text(h2.get_text(" "))
                if not title:
                    continue
                overview = h2.find_parent(class_="exhibition_overview") or h2.parent
                ctx_text = clean_text(overview.get_text(" ")) if overview else ""
                sd, ed, disp = parse_date_range(ctx_text)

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
                        flyer_pdf_url=flyer_pdf,
                        image_url=img_url,
                        skip_detail_fetch=True,
                    )
                )

        return items, primary_html
