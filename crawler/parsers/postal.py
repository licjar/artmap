from __future__ import annotations

import xml.etree.ElementTree as ET

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient
from crawler.models import RawExhibition, Venue
from crawler.parsers.base import (
    VenueParser,
    clean_text,
    extract_img_url,
    is_bad_image_url,
    make_soup,
)

ATOM_NS = {"atom": "https://www.w3.org/2005/Atom", "atom_http": "http://www.w3.org/2005/Atom"}


class PostalParser(VenueParser):
    venue_id = "postal"

    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        xml_text, _ = client.get_html(venue.list_url)
        root = ET.fromstring(xml_text)
        entries = root.findall("atom:entry", ATOM_NS) or root.findall("atom_http:entry", ATOM_NS)

        items: list[RawExhibition] = []
        for entry in entries:
            title_el = entry.find("atom:title", ATOM_NS)
            if title_el is None:
                title_el = entry.find("atom_http:title", ATOM_NS)
            title = clean_text(title_el.text if title_el is not None else "")
            if not title:
                continue

            # Keep exhibitions only; exclude one-off talks, craft classes, and character events
            if "展" not in title or any(
                skip in title
                for skip in ("談義", "教室", "ワークショップ", "講演会", "トークライブ", "バースデイ", "Public Program")
            ):
                continue

            link_url = ""
            for lk in entry.findall("{*}link"):
                if lk.attrib.get("rel", "alternate") == "alternate" and lk.attrib.get("href"):
                    link_url = lk.attrib["href"].strip()
                    break
            if not link_url:
                continue

            content_html = ""
            for tag_name in ("{*}content", "{*}summary"):
                c_el = entry.find(tag_name)
                if c_el is not None and c_el.text:
                    content_html += " " + c_el.text

            c_soup = make_soup(content_html)
            c_txt = clean_text(c_soup.get_text(" "))
            sd, ed, disp = parse_date_range(c_txt)
            img_url = extract_img_url(c_soup.find("img"), link_url)
            if is_bad_image_url(img_url):
                img_url = None

            items.append(
                RawExhibition(
                    venue_id=venue.id,
                    title=title,
                    url=link_url,
                    start_date=sd,
                    end_date=ed,
                    date_text=disp,
                    image_url=img_url,
                )
            )

        return items, xml_text
