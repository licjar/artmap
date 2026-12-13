from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import logging
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageOps

from crawler.http_client import HttpClient

logger = logging.getLogger(__name__)


@dataclass
class MediaResult:
    source_type: str  # "pdf" | "image" | "ogp" | "none"
    source_url: str | None = None
    thumb_front: str | None = None  # relative path inside .artmap/, e.g. "thumbs/id_p1.webp"
    thumb_back: str | None = None   # relative path inside .artmap/, e.g. "thumbs/id_p2.webp"
    aspect_ratio: float | None = None


def _save_webp(img: Image.Image, dest: Path, max_w: int, max_h: int, quality: int = 82) -> float:
    """Normalize image orientation/mode, resize within (max_w, max_h), save WebP, return w/h."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    w, h = img.size
    if w < 1 or h < 1:
        raise ValueError("Invalid image dimensions")

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, format="WEBP", quality=quality, method=4)
    return round(w / h, 4)


def convert_pdf_bytes_to_thumbs(
    pdf_bytes: bytes,
    ex_id: str,
    thumbs_dir: Path,
) -> tuple[str, str | None, float]:
    """Render page 1 (and page 2 if present) of a flyer PDF to WebP thumbnails."""
    if not pdf_bytes.startswith(b"%PDF"):
        raise ValueError("Payload is not a valid PDF")

    with tempfile.TemporaryDirectory(prefix="artmap_pdf_") as tmp:
        tmp_dir = Path(tmp)
        pdf_path = tmp_dir / "flyer.pdf"
        pdf_path.write_bytes(pdf_bytes)
        out_prefix = tmp_dir / "page"

        subprocess.run(
            [
                "pdftoppm",
                "-png",
                "-r",
                "150",
                "-f",
                "1",
                "-l",
                "2",
                str(pdf_path),
                str(out_prefix),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )

        rendered = sorted(tmp_dir.glob("page-*.png"))
        if not rendered:
            raise RuntimeError("pdftoppm produced no pages")

        front_dest = thumbs_dir / f"{ex_id}_p1.webp"
        with Image.open(rendered[0]) as im1:
            aspect = _save_webp(im1, front_dest, max_w=880, max_h=1245, quality=82)
        front_rel = f"thumbs/{front_dest.name}"

        back_rel: str | None = None
        if len(rendered) >= 2:
            back_dest = thumbs_dir / f"{ex_id}_p2.webp"
            with Image.open(rendered[1]) as im2:
                # Slightly higher max dimensions on back page so small flyer schedule/details stay sharp
                _save_webp(im2, back_dest, max_w=1080, max_h=1530, quality=83)
            back_rel = f"thumbs/{back_dest.name}"

        return front_rel, back_rel, aspect


def convert_image_bytes_to_thumb(
    img_bytes: bytes,
    ex_id: str,
    thumbs_dir: Path,
) -> tuple[str, float]:
    """Convert raster image bytes (JPEG/PNG/WebP/AVIF/GIF) to WebP thumbnail."""
    front_dest = thumbs_dir / f"{ex_id}_p1.webp"
    try:
        with Image.open(BytesIO(img_bytes)) as im:
            w, h = im.size
            if w < 64 or h < 64:
                raise ValueError(f"Image too small ({w}x{h}) to be an exhibition flyer/visual")
            aspect = _save_webp(im, front_dest, max_w=880, max_h=1245, quality=82)
            return f"thumbs/{front_dest.name}", aspect
    except Exception as pil_err:
        # Fallback to ImageMagick `magick` for formats Pillow might not decode (e.g. SVG/AVIF edge cases)
        with tempfile.TemporaryDirectory(prefix="artmap_img_") as tmp:
            src = Path(tmp) / "input"
            png = Path(tmp) / "out.png"
            src.write_bytes(img_bytes)
            res = subprocess.run(
                ["magick", f"{src}[0]", str(png)],
                capture_output=True,
                timeout=15,
            )
            if res.returncode != 0 or not png.exists():
                raise pil_err
            with Image.open(png) as im2:
                w, h = im2.size
                if w < 64 or h < 64:
                    raise ValueError(f"Image too small ({w}x{h})")
                aspect = _save_webp(im2, front_dest, max_w=880, max_h=1245, quality=82)
                return f"thumbs/{front_dest.name}", aspect


def process_exhibition_media(
    client: HttpClient,
    ex_id: str,
    thumbs_dir: Path,
    *,
    flyer_pdf_url: str | None,
    image_url: str | None,
    ogp_url: str | None = None,
    referer: str | None = None,
    existing_front: str | None = None,
    existing_back: str | None = None,
    existing_aspect: float | None = None,
    existing_source_url: str | None = None,
    existing_source_type: str | None = None,
    force: bool = False,
) -> MediaResult:
    """Download and build WebP thumbnails with fallback order: flyer PDF -> main image -> OGP."""
    candidates: list[tuple[str, str]] = []
    if flyer_pdf_url:
        candidates.append(("pdf", flyer_pdf_url))
    if image_url:
        candidates.append(("image", image_url))
    if ogp_url and ogp_url != image_url:
        candidates.append(("ogp", ogp_url))

    for source_type, url in candidates:
        # Reuse existing WebP thumbnail on disk if the exact same primary source URL is already processed
        if (
            not force
            and existing_source_url == url
            and existing_front
            and (thumbs_dir.parent / existing_front).exists()
        ):
            back_ok = (not existing_back) or (thumbs_dir.parent / existing_back).exists()
            if back_ok:
                return MediaResult(
                    source_type=existing_source_type or source_type,
                    source_url=url,
                    thumb_front=existing_front,
                    thumb_back=existing_back,
                    aspect_ratio=existing_aspect,
                )

        try:
            raw_bytes, ct = client.get_bytes(url, referer=referer)
            is_pdf = source_type == "pdf" or ct == "application/pdf" or raw_bytes.startswith(b"%PDF")
            if is_pdf:
                front_rel, back_rel, aspect = convert_pdf_bytes_to_thumbs(raw_bytes, ex_id, thumbs_dir)
                return MediaResult(
                    source_type="pdf",
                    source_url=url,
                    thumb_front=front_rel,
                    thumb_back=back_rel,
                    aspect_ratio=aspect,
                )
            else:
                front_rel, aspect = convert_image_bytes_to_thumb(raw_bytes, ex_id, thumbs_dir)
                # Ensure stale p2 doesn't linger if previously pdf
                stale_p2 = thumbs_dir / f"{ex_id}_p2.webp"
                if stale_p2.exists():
                    stale_p2.unlink(missing_ok=True)
                return MediaResult(
                    source_type=source_type,
                    source_url=url,
                    thumb_front=front_rel,
                    thumb_back=None,
                    aspect_ratio=aspect,
                )
        except Exception as exc:
            logger.debug("Media candidate failed (%s %s): %s", source_type, url, exc)
            continue

    return MediaResult(source_type="none")
