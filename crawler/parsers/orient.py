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


class OrientParser(VenueParser):
    venue_id = "orient"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        sections = soup.select("div.sectionLL")
        pending_dates: tuple[str | None, str | None, str | None] = (None, None, None)

        for sec in sections:
            h2_date = sec.select_one("h2.date")
            if h2_date:
                sd, ed, disp = parse_date_range(clean_text(h2_date.get_text(" ")))
                if sd:
                    pending_dates = (sd, ed, disp)
                continue

            h3_title = sec.select_one("h3.exhibitionTitle, h3")
            title = clean_text(h3_title.get_text(" ")) if h3_title else clean_text(sec.get_text(" "))
            if not title or "休館" in title:
                pending_dates = (None, None, None)
                continue

            a = sec.find("a", href=True)
            url = abs_url(final_url, a["href"]) if a else final_url
            skip_detail = a is None

            img_url = extract_img_url(sec.find("img"), final_url)
            if is_bad_image_url(img_url):
                img_url = None

            sd, ed, disp = pending_dates
            pending_dates = (None, None, None)

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=url or final_url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    image_url=img_url,
                    skip_detail_fetch=skip_detail,
                )
            )

        return items, html
