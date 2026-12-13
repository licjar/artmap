from __future__ import annotations

from crawler.http_client import HttpClient
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_detail_dates,
    find_flyer_pdf_url,
    find_main_visual_image,
    find_ogp_image,
    make_soup,
)


class MitsuiParser(VenueParser):
    venue_id = "mitsui"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,
            "https://www.mitsui-museum.jp/exhibition/next.html",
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

            title_el = soup.select_one("p.title")
            if not title_el:
                continue
            title = clean_text(title_el.get_text(" "))
            if not title:
                continue

            sd, ed, disp = extract_detail_dates(soup)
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
