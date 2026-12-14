from __future__ import annotations

import argparse
from io import BytesIO
import logging
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile

import requests

# Covers all Kanto museums from Hakone (139.02, 35.25) & Hayama/Yokosuka (35.25)
# to Saitama (35.87), Chiba (140.12), and Mito (140.47, 36.38).
DEFAULT_KANTO_BBOX = "138.92,35.15,140.65,36.50"
BUILDS_METADATA_URL = "https://build-metadata.protomaps.dev/builds.json"
GO_PMTILES_RELEASE_API = "https://api.github.com/repos/protomaps/go-pmtiles/releases/latest"


def ensure_pmtiles_binary(cache_dir: Path) -> Path:
    """Return path to `pmtiles` CLI binary, downloading go-pmtiles into cache_dir if needed."""
    sys_bin = shutil.which("pmtiles")
    if sys_bin:
        return Path(sys_bin)

    cached_bin = cache_dir / "bin" / "pmtiles"
    if cached_bin.exists() and os.access(cached_bin, os.X_OK):
        return cached_bin

    machine = platform.machine().lower()
    arch_token = "x86_64" if machine in ("x86_64", "amd64") else ("arm64" if machine in ("aarch64", "arm64") else "")
    if platform.system().lower() != "linux" or not arch_token:
        raise RuntimeError(
            f"pmtiles CLI not found in PATH and auto-download unsupported on {platform.system()}/{machine}"
        )

    logging.info("Downloading go-pmtiles CLI binary into %s ...", cached_bin)
    rel = requests.get(GO_PMTILES_RELEASE_API, timeout=20)
    rel.raise_for_status()
    target_suffix = f"Linux_{arch_token}.tar.gz"
    dl_url: str | None = None
    for asset in rel.json().get("assets", []):
        name = str(asset.get("name") or "")
        if name.endswith(target_suffix):
            dl_url = str(asset["browser_download_url"])
            break

    if not dl_url:
        raise RuntimeError(f"Could not find go-pmtiles asset ending with {target_suffix}")

    archive_resp = requests.get(dl_url, timeout=60)
    archive_resp.raise_for_status()

    cached_bin.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=BytesIO(archive_resp.content), mode="r:gz") as tf:
        tf.extract("pmtiles", path=cached_bin.parent)
    cached_bin.chmod(0o755)
    return cached_bin


def resolve_latest_protomaps_url() -> str:
    resp = requests.get(BUILDS_METADATA_URL, timeout=20)
    resp.raise_for_status()
    builds = resp.json()
    if not isinstance(builds, list) or not builds:
        raise RuntimeError("Unexpected builds.json payload from Protomaps")
    latest_key = builds[-1]["key"]
    return f"https://build.protomaps.com/{latest_key}"


def extract_kanto_pmtiles(
    output_file: Path,
    *,
    bbox: str = DEFAULT_KANTO_BBOX,
    max_zoom: int = 13,
    source_url: str | None = None,
    cache_dir: Path = Path(".cache/artmap"),
) -> Path:
    pmtiles_bin = ensure_pmtiles_binary(cache_dir)
    resolved_source = source_url or resolve_latest_protomaps_url()

    output_file.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temporary file outside Vault (or hidden tmp) and move atomically
    tmp_out = output_file.parent / f".{output_file.name}.tmp"
    if tmp_out.exists():
        tmp_out.unlink()

    cmd = [
        str(pmtiles_bin),
        "extract",
        resolved_source,
        str(tmp_out),
        f"--bbox={bbox}",
        f"--maxzoom={max_zoom}",
    ]
    logging.info(
        "Extracting Kanto OSM vector tiles (bbox=%s, maxzoom=%d) from %s ...",
        bbox,
        max_zoom,
        resolved_source,
    )
    subprocess.run(cmd, check=True)
    tmp_out.replace(output_file)
    size_mb = output_file.stat().st_size / (1024 * 1024)
    logging.info("Saved %s (%.1f MB)", output_file, size_mb)
    return output_file


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python3 -m crawler.map_extract",
        description="Extract offline Kanto OpenStreetMap vector basemap (kanto.pmtiles) into Vault/.artmap/.",
    )
    p.add_argument(
        "--vault",
        type=Path,
        default=Path(os.environ.get("ARTMAP_VAULT_DIR", "")) if os.environ.get("ARTMAP_VAULT_DIR") else None,
        help="Path to Obsidian Vault root.",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Explicit .artmap directory (overrides --vault).",
    )
    p.add_argument(
        "--data-subdir",
        type=str,
        default=".artmap",
        help="Subdirectory inside --vault (default: .artmap).",
    )
    p.add_argument(
        "--max-zoom",
        type=int,
        default=13,
        choices=(11, 12, 13, 14, 15),
        help="Maximum vector data zoom level (13 = ~72MB balanced, 14 = ~158MB detailed streets/buildings).",
    )
    p.add_argument(
        "--bbox",
        type=str,
        default=DEFAULT_KANTO_BBOX,
        help=f"min_lon,min_lat,max_lon,max_lat (default: {DEFAULT_KANTO_BBOX}).",
    )
    p.add_argument(
        "--source-url",
        type=str,
        default=None,
        help="Explicit Protomaps build URL (defaults to latest daily OSM build).",
    )
    args = p.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.output_dir:
        out_dir = args.output_dir.expanduser().resolve()
    elif args.vault:
        out_dir = args.vault.expanduser().resolve() / args.data_subdir
    else:
        out_dir = Path("dev-vault/.artmap").resolve()

    extract_kanto_pmtiles(
        output_file=out_dir / "kanto.pmtiles",
        bbox=args.bbox,
        max_zoom=args.max_zoom,
        source_url=args.source_url,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
