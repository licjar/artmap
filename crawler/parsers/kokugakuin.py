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


class KokugakuinParser(VenueParser):
    venue_id = "kokugakuin"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/special_exhibition/detail/']"):
            url = abs_url(final_url, a.get("href"))
            if not url or url in seen:
                continue
            txt = clean_text(a.get_text(" "))
            if not txt:
                continue
            seen.add(url)

            if "／" in txt:
                title_part, date_part = txt.split("／", 1)
            else:
                title_part, date_part = txt, txt

            title = clean_text(title_part)
            if not title:
                continue

            sd, ed, disp = parse_date_range(date_part)
            card = a.find_parent(["li", "article", "div"]) or a
            img_url = extract_img_url(card.find("img"), final_url)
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
            if len(items) >= 6:
                break

        return items, html
