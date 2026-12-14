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


class ChibaChuoParser(VenueParser):
    venue_id = "chiba_chuo"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,
            venue.site_url,
        ]
        items: list[RawExhibition] = []
        primary_html = ""
        seen: set[str] = set()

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
            for bad in soup.find_all(["header", "nav", "footer"]):
                bad.decompose()

            for a in soup.select("a[href*='/NATURAL/exhibition/events/']"):
                url = abs_url(final_url, a.get("href"))
                if not url or url in seen:
                    continue

                card = a.find_parent("li") or a
                full_txt = clean_text(card.get_text(" "))
                seen.add(url)

                heading = card.find(["h2", "h3", "h4"]) or card.select_one("[class*='title'], [class*='ttl']")
                if heading:
                    title = clean_text(heading.get_text(" "))
                else:
                    tmp = re.sub(r"^(?:開催中|予告|開催予定)?\s*(?:企画展示)?\s*(?:展示)?\s*", "", full_txt)
                    title = re.sub(r"\s*日程\s*20\d{2}年.*$", "", tmp).strip()

                img_tag = card.find("img")
                if not title and img_tag and img_tag.get("alt"):
                    title = clean_text(str(img_tag.get("alt")))

                # If top-page banner had only image without alt text, let detail page supply h1/title
                if not title:
                    try:
                        d_html, _ = client.get_html(url, referer=final_url)
                        d_soup = make_soup(d_html)
                        h1 = d_soup.find(["h1", "h2"])
                        if h1:
                            title = clean_text(h1.get_text(" "))
                    except Exception:
                        pass

                if not title:
                    continue

                sd, ed, disp = parse_date_range(full_txt)
                img_url = extract_img_url(img_tag, final_url)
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
                        category="企画展示",
                        image_url=img_url,
                    )
                )

        return items, primary_html
