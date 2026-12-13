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


class MachidaParser(VenueParser):
    venue_id = "machida"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,
            "https://hanga-museum.jp/exhibition/schedule",
        ]
        items: list[RawExhibition] = []
        primary_html = ""
        seen_urls: set[str] = set()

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
            for h3 in soup.find_all(["h3", "h4"]):
                a = h3.find("a", href=True)
                if not a or "/exhibition/index/" not in str(a["href"]):
                    continue
                url = abs_url(final_url, a["href"])
                if not url or url in seen_urls:
                    continue
                title = clean_text(a.get_text(" "))
                if not title:
                    continue
                seen_urls.add(url)

                box = h3.parent.parent if (h3.parent and h3.parent.parent) else h3.parent
                ctx_text = clean_text(box.get_text(" ")) if box else ""
                sd, ed, disp = parse_date_range(ctx_text)
                img_url = extract_img_url(box.find("img") if box else None, final_url)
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
                        image_url=img_url,
                    )
                )

        return items, primary_html
