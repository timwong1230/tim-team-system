"""Nightly copy of the order database.

Every bill lives in one SQLite file on the Render disk. Each morning after
close, a consistent snapshot is gzipped into DATA_DIR/backups (last 14 kept)
and uploaded to Google Drive, so losing the disk does not lose the sales.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .paths import DATA_DIR, DB_PATH

HK = ZoneInfo("Asia/Hong_Kong")
BACKUP_DIR = DATA_DIR / "backups"
STATUS_FILE = BACKUP_DIR / "last_backup.json"
KEEP_LOCAL = 14
# After the 2am close, before anyone opens the bar.
BACKUP_HOUR = 5
CHECK_EVERY_SECONDS = 30 * 60


def backups_enabled() -> bool:
    return os.getenv("POLAR_BACKUP_ENABLED", "1").strip() != "0"


def backup_folder_id() -> str:
    from .sheets_sync import evidence_folder_id

    return (os.getenv("POLAR_BACKUP_FOLDER_ID") or "").strip() or evidence_folder_id()


def make_snapshot(now: datetime | None = None) -> Path:
    now = (now or datetime.now(HK)).astimezone(HK)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y-%m-%d_%H%M")
    raw = BACKUP_DIR / f".snapshot-{stamp}.db"
    out = BACKUP_DIR / f"polar_order-{stamp}.db.gz"
    # sqlite3 backup copies a consistent state even while staff are ordering.
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(raw)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    with raw.open("rb") as fin, gzip.open(out, "wb") as fout:
        shutil.copyfileobj(fin, fout)
    raw.unlink(missing_ok=True)
    for old in sorted(BACKUP_DIR.glob("polar_order-*.db.gz"))[:-KEEP_LOCAL]:
        old.unlink(missing_ok=True)
    return out


def _upload(path: Path) -> tuple[str | None, str | None]:
    from .bank_evidence import _upload_to_drive
    from .sheets_sync import sheets_configured

    folder = backup_folder_id()
    if not folder or not sheets_configured():
        return None, "Google Drive not set up, so the copy is only on the server disk"
    try:
        info = _upload_to_drive(
            data=path.read_bytes(),
            filename=path.name,
            mime="application/gzip",
            folder_id=folder,
        )
    except Exception as exc:  # noqa: BLE001 — keep the local copy either way
        return None, str(exc)[:300]
    return info.get("drive_url") or info.get("file_id") or None, None


def run_backup(now: datetime | None = None, *, upload: bool = True) -> dict:
    now = (now or datetime.now(HK)).astimezone(HK)
    path = make_snapshot(now)
    drive_url, drive_error = _upload(path) if upload else (None, None)
    result = {
        "ok": True,
        "at": now.isoformat(timespec="minutes"),
        "file": path.name,
        "bytes": path.stat().st_size,
        "drive_url": drive_url,
        "drive_error": drive_error,
        "local_copies": len(list(BACKUP_DIR.glob("polar_order-*.db.gz"))),
    }
    STATUS_FILE.write_text(json.dumps(result), encoding="utf-8")
    return result


def last_backup() -> dict | None:
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def backup_due(now: datetime | None = None) -> bool:
    now = (now or datetime.now(HK)).astimezone(HK)
    if now.hour < BACKUP_HOUR:
        return False
    last = last_backup()
    if not last or not last.get("at"):
        return True
    try:
        done = datetime.fromisoformat(last["at"]).astimezone(HK).date()
    except ValueError:
        return True
    return done < now.date()


async def backup_loop() -> None:
    while True:
        try:
            if backup_due():
                result = await asyncio.to_thread(run_backup)
                print(
                    f"[polar] nightly backup {result['file']} "
                    f"drive={'ok' if result['drive_url'] else result['drive_error']}",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001 — retry on the next check
            print(f"[polar] nightly backup failed: {exc}", flush=True)
        await asyncio.sleep(CHECK_EVERY_SECONDS)
