from __future__ import annotations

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


class NezuParser(VenueParser):
    venue_id = "nezu"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        urls = [
            "https://www.nezu-muse.or.jp/jp/exhibitions/current/",
            "https://www.nezu-muse.or.jp/jp/exhibitions/upcoming/",
            venue.list_url,  # annual schedule
        ]
        items: list[RawExhibition] = []
        primary_html = ""

        for idx, page_url in enumerate(urls[:2]):
            try:
                html, final_url = client.get_html(page_url)
            except Exception:
                continue
            if not primary_html:
                primary_html = html
            soup = make_soup(html)
            for bad in soup.find_all(["header", "nav", "footer"]):
                bad.decompose()

            h2 = soup.find("h2")
            if not h2:
                continue
            title = clean_text(h2.get_text(" "))
            if not title:
                continue
            sd, ed, disp = extract_detail_dates(soup)
            flyer_pdf = find_flyer_pdf_url(soup, final_url)
            img_url = find_main_visual_image(soup, final_url) or find_ogp_image(soup, final_url)

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=final_url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    flyer_pdf_url=flyer_pdf,
                    image_url=img_url,
                    skip_detail_fetch=True,
                )
            )

        # Also harvest schedule entries (non-ended items)
        try:
            sched_html, sched_url = client.get_html(venue.list_url)
            if not primary_html:
                primary_html = sched_html
            soup = make_soup(sched_html)
            for h4 in soup.find_all("h4"):
                a = h4.find("a", href=True)
                if not a or "view-" not in str(a["href"]):
                    continue
                url = abs_url(sched_url, a["href"])
                if not url:
                    continue
                title = clean_text(a.get_text(" "))
                box = h4.parent.parent if (h4.parent and h4.parent.parent) else h4.parent
                ctx_text = clean_text(box.get_text(" ")) if box else ""
                sd, ed, disp = parse_date_range(ctx_text)
                img_url = extract_img_url(box.find("img") if box else None, sched_url)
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
        except Exception:
            pass

        return items, primary_html
