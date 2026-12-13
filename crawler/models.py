from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
from typing import Any


@dataclass(frozen=True)
class Venue:
    id: str
    name: str
    short_name: str
    area: str
    prefecture: str
    lat: float
    lng: float
    address: str
    site_url: str
    list_url: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "short_name": self.short_name,
            "area": self.area,
            "prefecture": self.prefecture,
            "lat": self.lat,
            "lng": self.lng,
            "address": self.address,
            "site_url": self.site_url,
        }


@dataclass
class RawExhibition:
    """Intermediate record produced by a venue parser before media processing."""

    venue_id: str
    title: str
    url: str
    start_date: str | None = None  # YYYY-MM-DD
    end_date: str | None = None    # YYYY-MM-DD
    date_text: str | None = None
    subtitle: str | None = None
    category: str | None = None
    flyer_pdf_url: str | None = None
    image_url: str | None = None
    skip_detail_fetch: bool = False

    def make_id(self) -> str:
        # Stable ID anchored on venue_id + canonical URL (or title+start_date if URL is shared list page)
        key = f"{self.venue_id}::{self.url}::{self.title.strip()}"
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
        return f"{self.venue_id}-{digest}"


@dataclass
class ExhibitionRecord:
    """Final serialized record written to Vault/.artmap/exhibitions.json."""

    id: str
    venue_id: str
    title: str
    url: str
    start_date: str | None = None
    end_date: str | None = None
    date_text: str | None = None
    subtitle: str | None = None
    category: str | None = None
    flyer_url: str | None = None
    image_source_type: str = "none"  # "pdf" | "image" | "ogp" | "none"
    thumb_front: str | None = None   # relative to .artmap/, e.g. "thumbs/tnm-xxxx_p1.webp"
    thumb_back: str | None = None    # relative to .artmap/, e.g. "thumbs/tnm-xxxx_p2.webp"
    aspect_ratio: float | None = None  # width / height of thumb_front
    fetched_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExhibitionRecord:
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered)


@dataclass
class VenueCrawlStatus:
    ok: bool
    count: int
    checked_at: str
    warning: str | None = None
    preserved_previous: bool = False
    fixture_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CrawlDataset:
    version: int = 1
    generated_at: str = ""
    venues: list[dict[str, Any]] = field(default_factory=list)
    exhibitions: list[ExhibitionRecord] = field(default_factory=list)
    venue_status: dict[str, VenueCrawlStatus] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "generated_at": self.generated_at,
            "venues": self.venues,
            "exhibitions": [e.to_dict() for e in self.exhibitions],
            "venue_status": {k: v.to_dict() for k, v in self.venue_status.items()},
        }
