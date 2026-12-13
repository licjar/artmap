from __future__ import annotations

import re

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_detail_dates,
    extract_img_url,
    find_flyer_pdf_url,
    find_main_visual_image,
    find_ogp_image,
    is_bad_image_url,
    make_soup,
)


class OperacityParser(VenueParser):
    venue_id = "operacity"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        html, final_url = client.get_html(venue.site_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = str(a["href"])
            if not (re.search(r"/ag/exh\d+/?", href) or "/ag/exh/detail.php?id=" in href):
                continue
            url = abs_url(final_url, href)
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)

            img_tag = a.find("img")
            img_url = extract_img_url(img_tag, final_url)
            if is_bad_image_url(img_url):
                img_url = None

            title = clean_text(str(img_tag.get("alt") or "")) if img_tag else clean_text(a.get_text(" "))
            sd: str | None = None
            ed: str | None = None
            disp: str | None = None
            flyer_pdf: str | None = None

            try:
                d_html, d_url = client.get_html(url, referer=final_url)
                d_soup = make_soup(d_html)
                if not title:
                    h1 = d_soup.find("h1")
                    if h1:
                        title = clean_text(h1.get_text(" "))
                    if (not title or "東京オペラシティ" in title) and d_soup.title:
                        title = clean_text(d_soup.title.get_text(" ").split("｜")[0].split("|")[0])
                sd, ed, disp = extract_detail_dates(d_soup)
                flyer_pdf = find_flyer_pdf_url(d_soup, d_url)
                if not img_url:
                    img_url = find_main_visual_image(d_soup, d_url) or find_ogp_image(d_soup, d_url)
            except Exception:
                sd, ed, disp = parse_date_range(clean_text((a.parent or a).get_text(" ")))

            if not title:
                continue
            title = re.sub(r"\s*20\d{2}年\d{1,2}月\d{1,2}日.*$", "", title).strip()

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    flyer_pdf_url=flyer_pdf,
                    image_url=img_url,
                    skip_detail_fetch=True,
                )
            )

        return items, html
