from __future__ import annotations

import re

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

PORTAL_URL = "https://www.artmuseums.go.jp/"


class MomatParser(VenueParser):
    venue_id = "momat"

    def _parse_direct(self, html: str, final_url: str, venue: Venue) -> list[RawExhibition]:
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()
        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/exhibitions/']"):
            href = str(a.get("href") or "")
            if "/craft-museum/" in href:
                continue
            url = abs_url(final_url, href)
            if not url or url.rstrip("/").endswith("/exhibitions") or url in seen:
                continue

            card = a.find_parent(["li", "article"]) or a.parent or a
            heading = card.find(["h2", "h3", "h4"]) or card.select_one("[class*='title']")
            ctx = clean_text(card.get_text(" "))
            title = clean_text(heading.get_text(" ")) if heading else clean_text(a.get_text(" "))
            if not title or title in ("東京国立近代美術館", "開催中の展覧会"):
                continue
            seen.add(url)

            sd, ed, disp = parse_date_range(ctx)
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
        return items

    def _parse_portal(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(PORTAL_URL)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='momat.go.jp/exhibitions/']"):
            href = str(a.get("href") or "")
            if "/craft-museum/" in href:
                continue
            url = abs_url(final_url, href)
            if not url or url in seen:
                continue

            card = a.find_parent("section", class_="exhibition-card") or a.parent
            if card is None:
                continue

            ctx = clean_text(card.get_text(" "))
            sd, ed, disp = parse_date_range(ctx)

            heading = card.find(["h2", "h3", "h4"]) or card.select_one("[class*='title'], [class*='ttl']")
            h_txt = clean_text(heading.get_text(" ")) if heading else ""
            if h_txt and h_txt != "東京国立近代美術館":
                title = h_txt
            else:
                tmp = re.sub(r"^.*?東京国立近代美術館\s*", "", ctx)
                title = re.sub(r"\s*20\d{2}年\d{1,2}月\d{1,2}日.*$", "", tmp).strip()

            if not title:
                continue
            seen.add(url)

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

        return items, html

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        try:
            html, final_url = client.get_html(venue.list_url)
            direct_items = self._parse_direct(html, final_url, venue)
            if direct_items:
                return direct_items, html
        except Exception:
            pass
        return self._parse_portal(client, venue)
