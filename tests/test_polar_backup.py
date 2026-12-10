"""Nightly database backup: consistent snapshot, retention, schedule, staff button."""

from __future__ import annotations

import gzip
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

_ROOT = Path(__file__).resolve().parents[1]
_POLAR = _ROOT / "polar-order"
if str(_POLAR) not in sys.path:
    sys.path.insert(0, str(_POLAR))

HK = ZoneInfo("Asia/Hong_Kong")


def _fresh():
    tmp = tempfile.mkdtemp(prefix="polar-backup-")
    os.environ["POLAR_DATA_DIR"] = tmp
    os.environ["POLAR_STAFF_PIN"] = "polar2026"
    os.environ.pop("POLAR_GSPREAD_KEY", None)

    import importlib

    import app.paths as paths
    import app.db as db
    import app.backup as backup
    import app.main as main

    importlib.reload(paths)
    importlib.reload(db)
    importlib.reload(backup)
    importlib.reload(main)
    return Path(tmp), db, backup, main


def test_snapshot_restores_bills_and_keeps_14():
    tmp, db, backup, _ = _fresh()
    db.init_db()
    conn = db.connect()
    tables = conn.execute("SELECT COUNT(*) AS c FROM tables").fetchone()["c"]
    conn.close()
    assert tables > 0

    start = datetime(2026, 12, 1, 5, 0, tzinfo=HK)
    for day in range(16):
        result = backup.run_backup(start + timedelta(days=day), upload=False)
    copies = sorted((tmp / "backups").glob("polar_order-*.db.gz"))
    assert len(copies) == 14
    assert copies[-1].name == result["file"] == "polar_order-2026-12-16_0500.db.gz"

    restored = tmp / "restored.db"
    restored.write_bytes(gzip.decompress(copies[-1].read_bytes()))
    check = sqlite3.connect(restored)
    assert check.execute("SELECT COUNT(*) FROM tables").fetchone()[0] == tables
    check.close()


def test_due_once_per_day_after_5am():
    _, db, backup, _ = _fresh()
    db.init_db()
    night = datetime(2026, 12, 10, 3, 0, tzinfo=HK)
    assert backup.backup_due(night) is False
    morning = datetime(2026, 12, 10, 5, 30, tzinfo=HK)
    assert backup.backup_due(morning) is True
    backup.run_backup(morning, upload=False)
    assert backup.backup_due(morning + timedelta(hours=12)) is False
    assert backup.backup_due(morning + timedelta(days=1)) is True


def test_without_drive_keeps_local_copy_and_says_so():
    _, db, backup, _ = _fresh()
    db.init_db()
    result = backup.run_backup(datetime(2026, 12, 10, 5, 0, tzinfo=HK))
    assert result["drive_url"] is None
    assert "Drive" in result["drive_error"]
    assert backup.last_backup()["file"] == result["file"]


def test_staff_backup_button():
    _, _, _, main = _fresh()
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        assert client.post("/api/staff/backup-now", data={"pin": "wrong"}).status_code == 401
        res = client.post("/api/staff/backup-now", data={"pin": "polar2026"})
        assert res.status_code == 200, res.text
        assert res.json()["file"].startswith("polar_order-")
        page = client.get("/staff/reports?pin=polar2026")
        assert page.status_code == 200
        assert "Database backup" in page.text
        assert res.json()["file"][:12] in page.text or "上次備份" in page.text
