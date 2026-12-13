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


class OkuraParser(VenueParser):
    venue_id = "okura"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,
            "https://www.shukokan.org/exhibition/future.html",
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

            for h2 in soup.find_all("h2"):
                title = clean_text(h2.get_text(" "))
                if not title or title in ("展覧会・イベント", "これからの展覧会・イベント"):
                    continue
                section = h2.parent or soup
                ctx_text = clean_text(section.get_text(" "))
                sd, ed, disp = parse_date_range(ctx_text)
                flyer_pdf = find_flyer_pdf_url(section, final_url)
                img_url = find_main_visual_image(section, final_url) or find_ogp_image(soup, final_url)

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
