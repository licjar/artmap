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


class SeikadoParser(VenueParser):
    venue_id = "seikado"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            "https://www.seikado.or.jp/current_exhibition",
            "https://www.seikado.or.jp/next_exhibition",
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
            for bad in soup.find_all(["header", "nav", "footer"]):
                bad.decompose()

            h4 = soup.select_one("h4.title") or soup.find("h4")
            if not h4:
                continue
            title = clean_text(h4.get_text(" "))
            if not title:
                continue

            ctx = h4.parent or soup
            sd, ed, disp = parse_date_range(clean_text(ctx.get_text(" ")))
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
