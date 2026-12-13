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


class KanagawaMomaParser(VenueParser):
    venue_id = "kanagawa_moma"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        seen_keys: set[str] = set()

        for h3 in soup.find_all("h3"):
            title = clean_text(h3.get_text(" "))
            if not title:
                continue
            card = h3.find_parent(["li", "article"]) or (
                h3.parent.parent if (h3.parent and h3.parent.parent) else h3.parent
            )
            if not card:
                continue
            ctx_text = clean_text(card.get_text(" "))
            sd, ed, disp = parse_date_range(ctx_text)

            a = h3.find("a", href=True) or card.find("a", href=True)
            url = abs_url(final_url, a["href"]) if a else None
            skip_detail = False
            if not url or url.endswith(".pdf"):
                url = final_url
                skip_detail = True

            key = f"{url}::{title}"
            if key in seen_keys:
                continue
            seen_keys.add(key)

            img_url = extract_img_url(card.find("img"), final_url)
            if is_bad_image_url(img_url):
                img_url = None

            # Note Kamakura Annex vs Hayama in subtitle if present
            sub = "鎌倉別館" if "鎌倉別館" in ctx_text else ("葉山館" if "葉山" in ctx_text else None)

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    subtitle=sub,
                    url=url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    image_url=img_url,
                    skip_detail_fetch=skip_detail,
                )
            )

        return items, html
