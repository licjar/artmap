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

AIR_QUERY_API = "https://www.kahaku.go.jp/json/air_query/air_query_api.php"


class KahakuParser(VenueParser):
    venue_id = "kahaku"

    def _parse_air_query(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        page_url = venue.site_url
        resp = client.session.post(
            AIR_QUERY_API,
            files={
                "cache_id": (None, "news00000070"),
                "setting_file": (None, "nbb00000070.json"),
                "block_file": (None, "nabi00216474.json"),
                "count": (None, "20"),
                "access_url": (None, "https://www.kahaku.go.jp/tenji/exhibitions.html"),
                "category__in": (None, "tenji_tokubetsu,tenji_kikaku,tenji_mini"),
                "order": (None, "date_desc"),
                "not_ues_cache": (None, "true"),
                "result": (None, "html"),
                "tag_filter_condition": (None, "OR"),
            },
            headers={"Referer": page_url},
            timeout=client.timeout,
        )
        resp.raise_for_status()
        fragment_html = resp.json().get("html") or ""
        soup = make_soup(fragment_html)
        items: list[RawExhibition] = []

        for a in soup.find_all("a", href=True):
            url = abs_url(page_url, str(a["href"]))
            if not url:
                continue
            full_txt = clean_text(a.get_text(" "))
            if not full_txt:
                continue

            cat: str | None = None
            for cand in ("特別展", "企画展", "その他の展示"):
                if full_txt.startswith(cand):
                    cat = cand
                    break

            m_title = re.search(r"開催終了\s+(.+?)\s+日程\s+20\d{2}年", full_txt)
            if m_title:
                title = m_title.group(1).strip()
            else:
                heading = a.find(["h2", "h3", "h4"]) or a.select_one("[class*='title'], [class*='ttl']")
                title = clean_text(heading.get_text(" ")) if heading else full_txt

            sd, ed, disp = parse_date_range(full_txt)
            if not sd or len(title) < 3:
                continue

            img_url = extract_img_url(a.find("img"), page_url)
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
                    category=cat,
                    image_url=img_url,
                )
            )
        return items, fragment_html

    def _parse_top_fallback(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.site_url, use_cache=False)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = str(a["href"])
            txt = clean_text(a.get_text(" "))
            if not txt:
                continue
            is_exh = "tenji-event/" in href or txt.startswith(("特別展", "企画展", "ミニ企画展", "科博NEWS展示"))
            if not is_exh:
                continue
            url = abs_url(final_url, href)
            if not url or url in seen:
                continue
            seen.add(url)

            card = a.parent or a
            sd, ed, disp = parse_date_range(clean_text(card.get_text(" ")))
            img_url = extract_img_url(card.find("img"), final_url)
            if is_bad_image_url(img_url):
                img_url = None

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=txt,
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
            items, frag = self._parse_air_query(client, venue)
            if items:
                return items, frag
        except Exception:
            pass
        return self._parse_top_fallback(client, venue)
