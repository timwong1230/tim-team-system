"""Shared test helpers."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def app_source() -> str:
    """app.py with m2_pages/*.py inlined, i.e. the full M+2 UI source."""
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tt_core.page_loader import combined_source

    return combined_source((ROOT / "app.py").read_text(encoding="utf-8"))
