from __future__ import annotations

import hashlib
from pathlib import Path
import re
import time
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_META_CHARSET_RE = re.compile(
    rb'<meta[^>]+charset=["\']?\s*([a-zA-Z0-9_\-]+)',
    re.IGNORECASE,
)


def decode_html_bytes(raw: bytes, header_encoding: str | None = None) -> str:
    """Decode HTML bytes without requests' ISO-8859-1 fallback mojibake."""
    candidates: list[str] = []
    if header_encoding and header_encoding.lower() not in ("iso-8859-1", "latin-1", "ascii"):
        candidates.append(header_encoding)

    head = raw[:4096]
    m = _META_CHARSET_RE.search(head)
    if m:
        meta_enc = m.group(1).decode("ascii", errors="ignore").strip()
        if meta_enc:
            if meta_enc.lower() in ("shift_jis", "shift-jis", "sjis", "x-sjis"):
                meta_enc = "cp932"
            candidates.append(meta_enc)

    candidates.extend(["utf-8", "cp932", "euc_jp"])

    seen: set[str] = set()
    for enc in candidates:
        key = enc.lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue

    return raw.decode("utf-8", errors="replace")


class HttpClient:
    def __init__(
        self,
        cache_dir: Path | None = None,
        cache_ttl_seconds: int = 3600,
        timeout: float = 20.0,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_ttl_seconds = cache_ttl_seconds
        self.timeout = timeout
        if self.cache_dir:
            (self.cache_dir / "html").mkdir(parents=True, exist_ok=True)
            (self.cache_dir / "bin").mkdir(parents=True, exist_ok=True)

        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
            }
        )
        retry = Retry(
            total=2,
            backoff_factor=0.6,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET", "HEAD"),
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=16, pool_maxsize=16)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _cache_file(self, subdir: str, url: str, ext: str) -> Path | None:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        return self.cache_dir / subdir / f"{digest}{ext}"

    def get_html(self, url: str, *, use_cache: bool = True, referer: str | None = None) -> tuple[str, str]:
        """Fetch HTML and return (decoded_html, final_url)."""
        cache_path = self._cache_file("html", url, ".html") if use_cache else None
        if cache_path and cache_path.exists():
            age = time.time() - cache_path.stat().st_mtime
            if age < self.cache_ttl_seconds:
                return cache_path.read_text(encoding="utf-8"), url

        headers = {"Referer": referer} if referer else None
        resp = self.session.get(url, timeout=self.timeout, headers=headers)
        resp.raise_for_status()

        # Pass explicit charset from Content-Type only if actually present
        ct = resp.headers.get("Content-Type", "")
        explicit_enc = resp.encoding if "charset=" in ct.lower() else None
        html = decode_html_bytes(resp.content, explicit_enc)

        if cache_path:
            cache_path.write_text(html, encoding="utf-8")
        return html, resp.url

    def get_bytes(
        self,
        url: str,
        *,
        use_cache: bool = True,
        referer: str | None = None,
        max_bytes: int = 35 * 1024 * 1024,
    ) -> tuple[bytes, str]:
        """Download binary file (PDF or image) with disk caching. Returns (bytes, content_type)."""
        cache_path = self._cache_file("bin", url, ".bin") if use_cache else None
        meta_path = self._cache_file("bin", url, ".ct") if use_cache else None
        if cache_path and cache_path.exists():
            ct = meta_path.read_text(encoding="utf-8").strip() if (meta_path and meta_path.exists()) else ""
            return cache_path.read_bytes(), ct

        headers = {"Referer": referer} if referer else None
        with self.session.get(url, timeout=self.timeout, headers=headers, stream=True) as resp:
            resp.raise_for_status()
            ct = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Asset exceeds max_bytes ({max_bytes}): {url}")
                chunks.append(chunk)
            data = b"".join(chunks)

        if cache_path:
            cache_path.write_bytes(data)
            if meta_path:
                meta_path.write_text(ct, encoding="utf-8")
        return data, ct


def abs_url(base: str, href: str | None) -> str | None:
    if not href:
        return None
    href = href.strip()
    if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
        return None
    return urljoin(base, href)
