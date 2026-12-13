from __future__ import annotations

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_img_url,
    find_ogp_image,
    is_bad_image_url,
    make_soup,
)


class MotParser(VenueParser):
    venue_id = "mot"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        # MOT top page renders active exhibition cards with /exhibitions/<slug>/ links
        html, final_url = client.get_html(venue.site_url)
        soup = make_soup(html)
        items: list[RawExhibition] = []
        seen_urls: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = str(a["href"])
            url = abs_url(final_url, href)
            if not url or "/exhibitions/" not in url:
                continue
            path = url.split("?", 1)[0].rstrip("/")
            if path.endswith(("/exhibitions", "/exhibitions/past")) or url.lower().endswith(".pdf"):
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)

            card = a.find_parent(class_="swiper-slide") or a.parent or a
            img_tag = a.find("img") or card.find("img")
            img_url = extract_img_url(img_tag, final_url)
            if is_bad_image_url(img_url):
                img_url = None

            # Title may be in img alt, heading, or fetched from detail page title/h1
            title = ""
            heading = card.find(["h2", "h3", "h4"]) or card.select_one("[class*='title']")
            if heading:
                title = clean_text(heading.get_text(" "))
            if not title and img_tag and img_tag.get("alt"):
                title = clean_text(str(img_tag.get("alt")))

            sd, ed, disp = parse_date_range(clean_text(card.get_text(" ")))

            # If top-page slider image has no alt text, inspect detail page for h1/og:title
            if not title:
                try:
                    d_html, d_url = client.get_html(url, referer=final_url)
                    d_soup = make_soup(d_html)
                    h1 = d_soup.find("h1")
                    if h1:
                        title = clean_text(h1.get_text(" "))
                    if not title and d_soup.title:
                        title = clean_text(d_soup.title.get_text(" ").split("|")[0])
                    if not img_url:
                        img_url = find_ogp_image(d_soup, d_url)
                except Exception:
                    continue

            if not title:
                continue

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
