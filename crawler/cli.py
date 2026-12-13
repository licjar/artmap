from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
import sys

from crawler.parsers import get_all_parsers
from crawler.pipeline import run_crawl
from crawler.venues import VENUES, VENUES_BY_ID


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python3 -m crawler",
        description="Crawl Kanto museum exhibitions and flyer thumbnails into an Obsidian Vault (.artmap/).",
    )
    p.add_argument(
        "--vault",
        type=Path,
        default=Path(os.environ.get("ARTMAP_VAULT_DIR", "")) if os.environ.get("ARTMAP_VAULT_DIR") else None,
        help="Path to Obsidian Vault root (writes into <vault>/.artmap/ by default).",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Explicit data output directory (overrides --vault; e.g., ./dev-vault/.artmap).",
    )
    p.add_argument(
        "--data-subdir",
        type=str,
        default=".artmap",
        help="Subdirectory inside --vault (default: .artmap).",
    )
    p.add_argument(
        "--venue",
        action="append",
        dest="venues",
        help="Crawl only specific venue ID(s). Can be specified multiple times.",
    )
    p.add_argument(
        "--list-venues",
        action="store_true",
        help="List all registered Kanto museum venue IDs and exit.",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=6,
        help="Number of concurrent venue workers (default: 6).",
    )
    p.add_argument(
        "--skip-media",
        action="store_true",
        help="Skip downloading/converting PDFs and images (metadata dry-run).",
    )
    p.add_argument(
        "--force-media",
        action="store_true",
        help="Re-download and re-render thumbnails even if already present.",
    )
    p.add_argument(
        "--prune-thumbs",
        action="store_true",
        help="Delete unreferenced WebP thumbnails after full crawl.",
    )
    p.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(".cache/artmap"),
        help="Local cache & failure HTML fixture directory (outside Vault).",
    )
    p.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.list_venues:
        for v in VENUES:
            print(f"{v.id:16s} | {v.area:10s} | {v.name} ({v.list_url})")
        return 0

    if args.output_dir:
        out_dir = args.output_dir.expanduser().resolve()
    elif args.vault:
        out_dir = (args.vault.expanduser().resolve()) / args.data_subdir
    else:
        out_dir = Path("dev-vault/.artmap").resolve()
        logging.info("No --vault specified; writing output to %s", out_dir)

    if args.venues:
        unknown = [vid for vid in args.venues if vid not in VENUES_BY_ID]
        if unknown:
            logging.error("Unknown venue ID(s): %s", ", ".join(unknown))
            return 2
        target_venues = [VENUES_BY_ID[vid] for vid in args.venues]
        prune = False
    else:
        target_venues = list(VENUES)
        prune = args.prune_thumbs

    parsers = get_all_parsers()
    dataset = run_crawl(
        venues=target_venues,
        parsers=parsers,
        output_dir=out_dir,
        cache_dir=args.cache_dir,
        workers=args.workers,
        skip_media=args.skip_media,
        force_media=args.force_media,
        prune_orphan_thumbs=prune,
    )

    ok_count = sum(1 for s in dataset.venue_status.values() if s.ok)
    warn_count = sum(1 for s in dataset.venue_status.values() if not s.ok)
    pdf_count = sum(1 for e in dataset.exhibitions if e.image_source_type == "pdf")
    back_count = sum(1 for e in dataset.exhibitions if e.thumb_back)
    thumb_count = sum(1 for e in dataset.exhibitions if e.thumb_front)

    logging.info(
        "Crawl finished: %d/%d venues OK (%d warnings), %d exhibitions (%d with thumbs, %d flyer PDFs, %d two-sided).",
        ok_count,
        len(target_venues),
        warn_count,
        len(dataset.exhibitions),
        thumb_count,
        pdf_count,
        back_count,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
