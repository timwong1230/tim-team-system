"""Load the M+2 page sections from ``m2_pages/`` into app.py's namespace.

Page code is exec'd into the caller's globals instead of being imported:
Streamlit runs app.py in a fresh namespace for every session rerun, while
imported modules are shared process-wide. Importing would make per-session
globals (``user``, ``is_leader`` ...) leak between concurrent users.
"""

from __future__ import annotations

import threading
from pathlib import Path
from types import CodeType

PAGES_DIR = Path(__file__).resolve().parent.parent / "m2_pages"

# Order matters only for readability/tests; definitions don't depend on it.
PAGE_MODULES: tuple[str, ...] = (
    "home",
    "coach_tim",
    "checkin",
    "dashboard",
    "iris_sync",
    "leaderboard",
    "quarterly_offers",
    "common_forms",
    "tool_hubs",
    "medical_uw",
    "cashflow",
    "protection_gap",
    "proposal",
    "pfin",
    "medical_finance",
    "recruit_compare",
    "prospects",
    "profile",
)

_lock = threading.Lock()
_compiled: dict[str, tuple[float, CodeType]] = {}


def page_path(name: str) -> Path:
    return PAGES_DIR / f"{name}.py"


def _code_for(name: str) -> CodeType:
    path = page_path(name)
    mtime = path.stat().st_mtime
    with _lock:
        hit = _compiled.get(name)
        if hit and hit[0] == mtime:
            return hit[1]
    code = compile(path.read_text(encoding="utf-8"), str(path), "exec")
    with _lock:
        _compiled[name] = (mtime, code)
    return code


def load_pages(namespace: dict) -> None:
    for name in PAGE_MODULES:
        exec(_code_for(name), namespace)  # noqa: S102


def combined_source(app_source: str) -> str:
    """app.py text with each page section inlined where ``load_pages`` is called."""
    marker = "load_pages(globals())\n"
    pages = "\n\n".join(page_path(n).read_text(encoding="utf-8") for n in PAGE_MODULES)
    return app_source.replace(marker, pages, 1)
