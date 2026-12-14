from __future__ import annotations

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    find_flyer_pdf_url,
    find_main_visual_image,
    find_ogp_image,
    make_soup,
)


class ArchivesParser(VenueParser):
    venue_id = "archives"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []

        # Look for active special/thematic exhibition section (#Sec_02)
        sec2 = soup.find(id="Sec_02")
        if sec2:
            sec_txt = clean_text(sec2.get_text(" "))
            if "準備を進めております" not in sec_txt:
                for a in sec2.find_all("a", href=True):
                    href = str(a["href"])
                    if "past.html" in href or href.startswith("#"):
                        continue
                    url = abs_url(final_url, href)
                    title = clean_text(a.get_text(" "))
                    if not url or not title:
                        continue
                    sd, ed, disp = parse_date_range(sec_txt)
                    items.append(
                        RawExhibition(
                            venue_id=venue.id,
                            title=title,
                            url=url,
                            start_date=sd,
                            end_date=ed,
                            date_text=disp,
                        )
                    )

        # Include ongoing permanent exhibition ("日本のあゆみ") so the venue remains visible during prep breaks
        perm_url = "https://www.archives.go.jp/exhibition/permanent_exhibition/"
        try:
            p_html, p_final = client.get_html(perm_url, referer=final_url)
            p_soup = make_soup(p_html)
            img_url = find_main_visual_image(p_soup, p_final) or find_ogp_image(p_soup, p_final)
            flyer_pdf = find_flyer_pdf_url(p_soup, p_final)
        except Exception:
            p_final = perm_url
            img_url = None
            flyer_pdf = None

        items.append(
            RawExhibition(
                venue_id=venue.id,
                title="常設展「日本のあゆみ」",
                url=p_final,
                date_text="通年開催",
                category="常設展",
                flyer_pdf_url=flyer_pdf,
                image_url=img_url,
                skip_detail_fetch=True,
            )
        )

        return items, html
