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


class MomasParser(VenueParser):
    venue_id = "momas"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []

        for art in soup.select("article.momas-ex-current-item, article.momas-ex-card"):
            a = art.find("a", href=True)
            if not a:
                continue
            url = abs_url(final_url, a["href"])
            if not url:
                continue
            h3 = art.select_one(".momas-ex-current-title, .momas-ex-card-title, h3, h4")
            title = clean_text(h3.get_text(" ")) if h3 else clean_text(a.get_text(" "))
            if not title:
                continue

            ctx_text = clean_text(art.get_text(" "))
            sd, ed, disp = parse_date_range(ctx_text)
            img_url = extract_img_url(art.find("img"), final_url)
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

        return items, html
