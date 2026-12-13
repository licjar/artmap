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


class YokohamaParser(VenueParser):
    venue_id = "yokohama"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for h3 in soup.find_all(["h3", "h2"]):
            a = h3.find("a", href=True) or h3.find_parent("a", href=True)
            if not a:
                # Check sibling/parent container for link
                box = h3.parent.parent if (h3.parent and h3.parent.parent) else h3.parent
                a = box.find("a", href=True) if box else None
            if not a:
                continue
            href = str(a["href"])
            if "/exhibition/" not in href or href.rstrip("/").endswith("/exhibition"):
                continue
            url = abs_url(final_url, href)
            if not url or url in seen_urls:
                continue

            title = clean_text(h3.get_text(" "))
            if not title or title in ("開催中", "予告"):
                continue
            seen_urls.add(url)

            card = h3.find_parent(["li", "article"]) or (
                h3.parent.parent if (h3.parent and h3.parent.parent) else h3.parent
            )
            ctx_text = clean_text(card.get_text(" ")) if card else ""
            sd, ed, disp = parse_date_range(ctx_text)
            img_url = extract_img_url(card.find("img") if card else None, final_url)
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

        return items, html
