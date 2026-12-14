from __future__ import annotations

from abc import ABC, abstractmethod
import json
import logging
from pathlib import Path
import re
from urllib.parse import unquote, urlparse
import warnings

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from crawler.dates import parse_date_range
from crawler.http_client import HttpClient, abs_url
from crawler.models import RawExhibition, Venue

logger = logging.getLogger(__name__)

_FLYER_POS_KEYWORDS = (
    "チラシ",
    "フライヤー",
    "リーフレット",
    "ポスター",
    "パンフレット",
    "flyer",
    "flier",
    "leaflet",
    "chirashi",
    "tirasi",
    "poster",
    "pamphlet",
    "brochure",
)

_FLYER_NEG_KEYWORDS = (
    "目録",
    "出品",
    "作品リスト",
    "展示リスト",
    "リスト",
    "作品一覧",
    "プレス",
    "報道",
    "決算",
    "年報",
    "紀要",
    "研究報告",
    "要項",
    "規約",
    "規程",
    "定款",
    "申込",
    "申請",
    "団体",
    "学校",
    "ワークシート",
    "フロアマップ",
    "ガイドマップ",
    "館内マップ",
    "バリアフリー",
    "アクセス",
    "休館",
    "開館カレンダー",
    "アンケート",
    "mokuroku",
    "list",
    "press",
    "release",
    "catalog",
    "map",
    "worksheet",
    "application",
    "guideline",
    "annual",
)

_BAD_IMG_PATTERNS = re.compile(
    r"(?:logo|icon|btn|button|arrow|banner_nav|spacer|noimage|no_image|no-image|"
    r"ogp_default|default_ogp|common_ogp|site_ogp|sns_|share_|twitter|facebook|instagram|youtube|"
    r"line_|pagetop|loading|spinner)",
    re.IGNORECASE,
)


def make_soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def clean_text(text: str | None) -> str:
    if not text:
        return ""
    s = re.sub(r"\s+", " ", text).strip()
    return s


def extract_img_url(img: Tag | None, base_url: str) -> str | None:
    if img is None:
        return None
    for attr in ("data-src", "data-lazy-src", "data-original", "src"):
        val = img.get(attr)
        if isinstance(val, str) and val.strip() and not val.strip().startswith("data:"):
            return abs_url(base_url, val.strip())
    srcset = img.get("srcset") or img.get("data-srcset")
    if isinstance(srcset, str) and srcset.strip():
        first = srcset.split(",")[0].strip().split()[0]
        if first and not first.startswith("data:"):
            return abs_url(base_url, first)
    return None


def is_bad_image_url(url: str | None) -> bool:
    if not url:
        return True
    parsed = urlparse(url)
    path_lower = unquote(parsed.path).lower()
    if path_lower.endswith((".svg", ".ico")):
        return True
    filename = Path(path_lower).name
    if _BAD_IMG_PATTERNS.search(filename):
        return True
    return False


def find_flyer_pdf_url(soup: BeautifulSoup, page_url: str) -> str | None:
    """Locate an exhibition flyer/leaflet PDF link on a detail page, rejecting catalogs/press releases."""
    best_url: str | None = None
    best_score = 0

    for a in soup.find_all("a", href=True):
        href_raw = str(a["href"]).strip()
        full_url = abs_url(page_url, href_raw)
        if not full_url:
            continue
        parsed = urlparse(full_url)
        path_lower = unquote(parsed.path).lower()
        if not path_lower.endswith(".pdf"):
            continue

        link_text = clean_text(a.get_text(" "))
        title_attr = clean_text(str(a.get("title") or "") + " " + str(a.get("aria-label") or ""))
        img_alts = " ".join(
            clean_text(str(im.get("alt") or "")) for im in a.find_all("img")
        )
        filename = Path(path_lower).name
        direct_haystack = f"{link_text} {title_attr} {img_alts} {filename}".lower()

        parent_text = ""
        if a.parent:
            parent_text = clean_text(a.parent.get_text(" "))[:140].lower()

        if any(neg in direct_haystack for neg in _FLYER_NEG_KEYWORDS):
            continue
        if any(neg in parent_text for neg in _FLYER_NEG_KEYWORDS) and not any(
            pos in direct_haystack for pos in _FLYER_POS_KEYWORDS
        ):
            continue

        score = 0
        for pos in _FLYER_POS_KEYWORDS:
            if pos in direct_haystack:
                score += 25
            elif pos in parent_text:
                score += 14

        if score > best_score:
            best_score = score
            best_url = full_url

    return best_url if best_score >= 12 else None


def find_ogp_image(soup: BeautifulSoup, page_url: str) -> str | None:
    for prop in ("og:image", "twitter:image", "twitter:image:src"):
        meta = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if meta and meta.get("content"):
            url = abs_url(page_url, str(meta["content"]).strip())
            if url and not is_bad_image_url(url):
                return url
    return None


def find_main_visual_image(soup: BeautifulSoup, page_url: str) -> str | None:
    roots = []
    for candidate in (soup.find("main"), soup.find("article"), soup.body, soup):
        if candidate is not None and candidate not in roots:
            roots.append(candidate)

    for root in roots:
        for img in root.find_all("img"):
            if img.find_parent(["header", "footer", "nav"]):
                continue
            url = extract_img_url(img, page_url)
            if not url or is_bad_image_url(url):
                continue

            w_attr = str(img.get("width") or "").strip()
            h_attr = str(img.get("height") or "").strip()
            if w_attr.isdigit() and int(w_attr) < 140:
                continue
            if h_attr.isdigit() and int(h_attr) < 140:
                continue

            alt_cls = " ".join(
                [
                    str(img.get("alt") or ""),
                    " ".join(img.get("class") or []),
                ]
            ).lower()
            if any(skip in alt_cls for skip in ("logo", "icon", "banner", "btn", "arrow")):
                continue
            return url
    return None


def extract_detail_dates(soup: BeautifulSoup) -> tuple[str | None, str | None, str | None]:
    # 1. Check JSON-LD Event / ExhibitionEvent
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw_json = script.string or script.get_text()
        if not raw_json:
            continue
        try:
            payload = json.loads(raw_json)
        except Exception:
            continue
        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            subitems = graph if isinstance(graph, list) else [item]
            for obj in subitems:
                if not isinstance(obj, dict):
                    continue
                t = str(obj.get("@type") or "")
                if "Event" in t:
                    sd_raw = str(obj.get("startDate") or "")[:10]
                    ed_raw = str(obj.get("endDate") or "")[:10]
                    if re.match(r"^20\d{2}-\d{2}-\d{2}$", sd_raw):
                        ed = ed_raw if re.match(r"^20\d{2}-\d{2}-\d{2}$", ed_raw) else None
                        date_text = f"{sd_raw} 〜 {ed}" if ed else f"{sd_raw} 〜"
                        return sd_raw, ed, date_text

    # 2. Check structured label pairs (<dt>会期</dt><dd>...</dd> or <th>会期</th><td>...</td>)
    for label_tag in soup.find_all(["dt", "th"]):
        label = clean_text(label_tag.get_text())
        if any(k in label for k in ("会期", "開催期間", "期間", "開催日", "日程")):
            val_tag = label_tag.find_next_sibling(["dd", "td"])
            if val_tag:
                val_text = clean_text(val_tag.get_text(" "))
                sd, ed, disp = parse_date_range(val_text)
                if sd:
                    return sd, ed, disp

    # 3. Scan main text blocks for explicit date ranges (excluding nav/header/footer noise)
    root = soup.find("main") or soup.find("article") or soup.body or soup
    chunks: list[str] = []
    for node in root.find_all(["p", "dd", "td", "div", "span", "li", "time"]):
        if node.find_parent(["header", "footer", "nav"]):
            continue
        txt = clean_text(node.get_text(" "))
        if 8 <= len(txt) <= 240 and any(ch in txt for ch in ("月", "/", ".", "-")):
            chunks.append(txt)
            if len(chunks) >= 60:
                break
    text_sample = " | ".join(chunks) if chunks else clean_text(root.get_text(" "))[:4500]
    sd, ed, _ = parse_date_range(text_sample)
    if sd:
        disp_short = f"{sd} 〜 {ed}" if ed else f"{sd} 〜"
        return sd, ed, disp_short

    return None, None, None


def enrich_from_detail_page(
    client: HttpClient,
    raw: RawExhibition,
    venue: Venue,
) -> tuple[RawExhibition, str | None]:
    """Fetch raw.url to discover flyer PDFs, fill missing dates, and extract fallback OGP/visuals.

    Returns (updated_raw, ogp_image_url).
    """
    if raw.skip_detail_fetch or not raw.url:
        return raw, None
    # Avoid fetching if URL is identical to list_url with only a fragment
    if raw.url.split("#")[0].rstrip("/") == venue.list_url.split("#")[0].rstrip("/"):
        return raw, None
    if raw.url.lower().endswith(".pdf"):
        if not raw.flyer_pdf_url:
            raw.flyer_pdf_url = raw.url
        return raw, None

    try:
        html, final_url = client.get_html(raw.url, referer=venue.list_url)
    except Exception as exc:
        logger.debug("Detail fetch skipped for %s (%s): %s", raw.title, raw.url, exc)
        return raw, None

    soup = make_soup(html)

    if not raw.flyer_pdf_url:
        raw.flyer_pdf_url = find_flyer_pdf_url(soup, final_url)

    if not raw.start_date:
        sd, ed, disp = extract_detail_dates(soup)
        if sd:
            raw.start_date = sd
            raw.end_date = ed
            if not raw.date_text:
                raw.date_text = disp

    ogp_url = find_ogp_image(soup, final_url)
    if not raw.image_url or is_bad_image_url(raw.image_url):
        raw.image_url = find_main_visual_image(soup, final_url)

    return raw, ogp_url


class VenueParser(ABC):
    """Deterministic parser interface for a single museum."""

    venue_id: str

    @abstractmethod
    def parse(self, client: HttpClient, venue: Venue) -> tuple[list[RawExhibition], str]:
        """Fetch and parse exhibitions for `venue`.

        Returns `(raw_exhibitions, primary_raw_html)` so the pipeline can store
        `primary_raw_html` as a fixture whenever validation/count warnings occur.
        """
        raise NotImplementedError
