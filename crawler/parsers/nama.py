from __future__ import annotations

import re

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    find_flyer_pdf_url,
    find_main_visual_image,
    find_ogp_image,
    make_soup,
)


class NamaParser(VenueParser):
    venue_id = "nama"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.list_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for a in soup.select("a[href*='exhibitions/']"):
            raw_href = str(a.get("href") or "").split("?", 1)[0]
            url = abs_url(final_url, raw_href)
            if not url or not url.endswith(".html") or url in seen_urls:
                continue
            seen_urls.add(url)

            try:
                d_html, d_url = client.get_html(url, referer=final_url)
            except Exception:
                continue
            d_soup = make_soup(d_html)
            for bad in d_soup.find_all(["header", "nav", "footer"]):
                bad.decompose()

            h1 = d_soup.find(["h1", "h2"])
            title = clean_text(h1.get_text(" ")) if h1 else ""
            if (not title or "国立近現代建築資料館" in title) and d_soup.title:
                title = clean_text(d_soup.title.get_text(" ").split("|")[0].split("｜")[0])
            if not title:
                continue

            # NAMA often holds 2-part exhibitions (第1部 / 第2部); compute overall min(start)..max(end)
            body_txt = clean_text(d_soup.get_text(" "))
            starts: list[str] = []
            ends: list[str] = []
            for m in re.finditer(r"20\d{2}年\d{1,2}月\d{1,2}日[^。]{0,16}?[～〜\-－—–][^。]{0,24}?\d{1,2}月\d{1,2}日", body_txt):
                s_i, e_i, _ = parse_date_range(m.group(0))
                if s_i:
                    starts.append(s_i)
                if e_i:
                    ends.append(e_i)

            if starts and ends:
                sd, ed = min(starts), max(ends)
                disp = f"{sd} 〜 {ed}"
            else:
                sd, ed, disp = parse_date_range(body_txt)

            flyer_pdf = find_flyer_pdf_url(d_soup, d_url)
            img_url = find_main_visual_image(d_soup, d_url) or find_ogp_image(d_soup, d_url)

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=d_url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    flyer_pdf_url=flyer_pdf,
                    image_url=img_url,
                    skip_detail_fetch=True,
                )
            )

        return items, html
