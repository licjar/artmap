from __future__ import annotations

from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import VenueParser, clean_text, make_soup


class FuchuParser(VenueParser):
    venue_id = "fuchu"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        for bad in soup.find_all(["header", "nav", "footer"]):
            bad.decompose()

        items: list[RawExhibition] = []
        # Top entries on kikakuten/index.html are the latest/current exhibitions; inspect top 3
        for a in soup.select("a[href*='/art/tenrankai/kikakuten/']"):
            href = str(a["href"])
            if href.endswith("index.html"):
                continue
            url = abs_url(final_url, href)
            title = clean_text(a.get_text(" "))
            if not url or not title:
                continue
            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=url,
                    category="企画展",
                )
            )
            if len(items) >= 3:
                break

        return items, html
