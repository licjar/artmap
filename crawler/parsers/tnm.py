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


class TnmParser(VenueParser):
    venue_id = "tnm"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            venue.list_url,  # cid=1 (特別展)
            "https://www.tnm.jp/modules/r_exhibition/index.php?controller=ctg&cid=2",  # 総合文化展・特集
        ]
        items: list[RawExhibition] = []
        primary_html = ""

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
            for h2 in soup.select("h2.title"):
                title = clean_text(h2.get_text(" "))
                if not title:
                    continue
                card = h2.find_parent("li") or h2.find_parent("article") or (h2.parent.parent if h2.parent else h2)
                if card is None:
                    continue
                card_text = clean_text(card.get_text(" "))
                sd, ed, disp = parse_date_range(card_text)
                if not sd:
                    continue
                a = card.find("a", href=True)
                url = abs_url(final_url, a["href"]) if a else final_url
                if not url:
                    continue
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
                        category="特別展" if idx == 0 else "特集・総合文化展",
                        image_url=img_url,
                    )
                )

        return items, primary_html
