from __future__ import annotations

import copy
import logging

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

logger = logging.getLogger(__name__)


class WatariumParser(VenueParser):
    venue_id = "watarium"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        primary_html, final_url = client.get_html(venue.list_url)
        soup = make_soup(primary_html)

        # Check top page hero banner for poster image & any newly posted exhibition link
        hero_images_by_url: dict[str, str] = {}
        try:
            top_html, top_url = client.get_html(venue.site_url, referer=final_url)
            top_soup = make_soup(top_html)
            for a in top_soup.select("a.topMainLink[href], a[href*='/exhibition/']"):
                u = abs_url(top_url, str(a.get("href") or ""))
                img = a.find("img")
                img_u = extract_img_url(img, top_url)
                if u and img_u and not is_bad_image_url(img_u):
                    hero_images_by_url[u.rstrip("/")] = img_u
        except Exception as exc:
            logger.debug("[watarium] top page fetch failed (%s): %s", venue.site_url, exc)

        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        # `/jp/exhibition/` lists 30+ years of archives grouped by `section.eachBox` (newest years first).
        # Inspect only the top 3 year sections so every emitted item carries parsed dates without scanning 1990s items.
        sections = soup.select("section.eachBox")[:3]
        for sec in sections:
            for li in sec.select("li.eachBoxListItem"):
                txt_p = li.select_one("p.eachBoxTxt") or li
                link = None
                for candidate in txt_p.find_all("a", href=True):
                    c_txt = clean_text(candidate.get_text(" "))
                    if c_txt and "movie" not in c_txt.lower():
                        link = candidate
                        break
                if not link:
                    continue

                title = clean_text(link.get_text(" "))
                url = abs_url(final_url, str(link.get("href") or ""))
                if not title or not url or url in seen_urls:
                    continue

                day_p = li.select_one("p.eachBoxDay")
                raw_date = None
                if day_p:
                    # Strip struck-through dates (e.g. `2026. <s>6.7</s> 7.12` when extended)
                    day_clone = copy.copy(day_p)
                    for struck in day_clone.find_all(["s", "del", "strike"]):
                        struck.decompose()
                    raw_date = clean_text(day_clone.get_text(" "))

                start_date, end_date, date_text = parse_date_range(raw_date)
                img_url = hero_images_by_url.get(url.rstrip("/"))

                seen_urls.add(url)
                items.append(
                    RawExhibition(
                        venue_id=venue.id,
                        title=title,
                        url=url,
                        start_date=start_date,
                        end_date=end_date,
                        date_text=date_text,
                        image_url=img_url,
                    )
                )

        return items, primary_html
