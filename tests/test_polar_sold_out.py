"""Staff can mark an item sold out; guests stop seeing and ordering it."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_POLAR = _ROOT / "polar-order"
if str(_POLAR) not in sys.path:
    sys.path.insert(0, str(_POLAR))

PIN = "polar2026"


def _fresh_app(tmp: str):
    os.environ["POLAR_DATA_DIR"] = tmp
    os.environ["POLAR_STAFF_PIN"] = PIN

    import importlib

    import app.paths as paths
    import app.db as db
    import app.main as main

    importlib.reload(paths)
    importlib.reload(db)
    importlib.reload(main)
    return main


def _guest_ids(client) -> set[str]:
    html = client.get("/t/TABLE1").text
    import re

    return set(re.findall(r'data-id="([^"]+)"', html))


def test_sold_out_hides_from_guest_and_survives_restart():
    tmp = tempfile.mkdtemp(prefix="polar-soldout-")
    main = _fresh_app(tmp)
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        client.post("/api/t/TABLE1/welcome", json={"guest_name": "Sold", "party_size": 2})
        assert "coke" in _guest_ids(client)

        assert client.post(
            "/api/staff/sold-out", json={"pin": "nope", "item_id": "coke", "sold_out": True}
        ).status_code == 401
        assert client.post(
            "/api/staff/sold-out", json={"pin": PIN, "item_id": "not-real", "sold_out": True}
        ).status_code == 404

        res = client.post(
            "/api/staff/sold-out", json={"pin": PIN, "item_id": "coke", "sold_out": True}
        )
        assert res.status_code == 200, res.text
        assert res.json()["sold_out_count"] == 1
        assert "coke" not in _guest_ids(client)

        blocked = client.post(
            "/api/t/TABLE1/orders", json={"items": [{"item_id": "coke", "qty": 1}]}
        )
        assert blocked.status_code == 400
        assert "sold out" in blocked.json()["detail"]

        staff_menu = client.get(f"/staff/order/TABLE1?pin={PIN}").text
        assert 'data-id="coke"' in staff_menu
        assert "chip-sold-out" in staff_menu

        page = client.get(f"/staff/sold-out?pin={PIN}")
        assert page.status_code == 200
        assert 'class="sold-out-row is-sold-out" data-id="coke"' in " ".join(page.text.split())
        assert client.get("/staff/sold-out?pin=bad").status_code == 401

    # A redeploy re-runs sync_menu; the flag must not be wiped.
    main = _fresh_app(tmp)
    with TestClient(main.app) as client:
        assert "coke" not in _guest_ids(client)
        client.post(
            "/api/staff/sold-out", json={"pin": PIN, "item_id": "coke", "sold_out": False}
        )
        assert "coke" in _guest_ids(client)
        ok = client.post(
            "/api/t/TABLE1/orders", json={"items": [{"item_id": "coke", "qty": 1}]}
        )
        assert ok.status_code == 200, ok.text
