"""Staff board shows how long each open order has waited."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_POLAR = _ROOT / "polar-order"
if str(_POLAR) not in sys.path:
    sys.path.insert(0, str(_POLAR))


def test_board_script_flags_slow_orders():
    js = (_POLAR / "static/js/staff.js").read_text(encoding="utf-8")
    assert "WAIT_WARN_MIN = 15" in js
    assert "WAIT_LATE_MIN = 25" in js
    assert "data-wait-since" in js
    assert 'o.status === "served"' in js
    assert "setInterval(refreshWaits" in js
    css = (_POLAR / "static/css/app.css").read_text(encoding="utf-8")
    assert ".wait-time.wait-late" in css
    assert ".card.is-late" in css


def test_orders_api_gives_created_at_and_assets_are_fingerprinted():
    tmp = tempfile.mkdtemp(prefix="polar-wait-")
    os.environ["POLAR_DATA_DIR"] = tmp
    os.environ["POLAR_STAFF_PIN"] = "polar2026"
    os.environ.pop("POLAR_ASSET_VERSION", None)

    import importlib

    import app.paths as paths
    import app.db as db
    import app.main as main

    importlib.reload(paths)
    importlib.reload(db)
    importlib.reload(main)

    from fastapi.testclient import TestClient

    assert len(main.ASSET_VERSION) == 10
    with TestClient(main.app) as client:
        client.post("/api/t/TABLE1/welcome", json={"guest_name": "Wait", "party_size": 2})
        placed = client.post(
            "/api/t/TABLE1/orders", json={"items": [{"item_id": "coke", "qty": 1}]}
        )
        assert placed.status_code == 200, placed.text
        orders = client.get("/api/staff/orders?pin=polar2026").json()
        assert orders and orders[0]["created_at"]
        board = client.get("/staff/board?pin=polar2026")
        assert f"staff.js?v={main.ASSET_VERSION}" in board.text
