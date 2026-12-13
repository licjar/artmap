from __future__ import annotations

import importlib
import inspect
from pathlib import Path
import pkgutil

from crawler.parsers.base import VenueParser


def get_all_parsers() -> dict[str, VenueParser]:
    """Auto-discover all VenueParser subclasses across modules in `crawler.parsers`."""
    registry: dict[str, VenueParser] = {}
    pkg_dir = Path(__file__).parent
    for mod_info in pkgutil.iter_modules([str(pkg_dir)]):
        if mod_info.name in ("base", "__init__") or mod_info.name.startswith("_"):
            continue
        module = importlib.import_module(f"crawler.parsers.{mod_info.name}")
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if issubclass(obj, VenueParser) and obj is not VenueParser:
                vid = getattr(obj, "venue_id", None)
                if vid:
                    registry[vid] = obj()
    return registry
