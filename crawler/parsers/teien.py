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


class TeienParser(VenueParser):
    venue_id = "teien"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        primary_html, final_url = client.get_html(venue.list_url)
        soup = make_soup(primary_html)

        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for card in soup.select("article.p-listExhibition__item"):
            link = card.select_one("a.p-listExhibition__link[href]") or card.find("a", href=True)
            if not link:
                continue
            url = abs_url(final_url, str(link.get("href") or ""))
            if not url or url in seen_urls:
                continue

            heading = card.select_one("h2.p-listExhibition__heading") or card.find(["h2", "h3"])
            title = clean_text(heading.get_text(" ")) if heading else ""
            if not title:
                continue

            # Reject cards explicitly tagged as closed/past if ever mixed onto main tab
            tags_text = " ".join(
                clean_text(t.get_text(" ")) for t in card.select(".p-listExhibition__tag, .c-tag")
            )
            if "終了" in tags_text:
                continue

            date_node = card.select_one(".p-listExhibition__date") or card.select_one(".c-date")
            raw_date = clean_text(date_node.get_text(" ")) if date_node else None
            start_date, end_date, date_text = parse_date_range(raw_date)

            img_node = card.select_one("figure.p-listExhibition__thumb img") or card.find("img")
            img_url = extract_img_url(img_node, final_url)
            if is_bad_image_url(img_url):
                img_url = None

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
