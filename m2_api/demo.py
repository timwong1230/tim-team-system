"""Rehearse the CSV cutover on an empty, local, disposable m2demo database."""

import csv
import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from psycopg.conninfo import conninfo_to_dict

from tt_core.constants import SHEET_SCHEMAS
from tt_core.passwords import hash_password
from . import transfer
from .db import dsn


def generate(root: Path, password: str):
    now = datetime.now(transfer.HK)
    today = now.date()
    rows = {sheet: [] for sheet in transfer.REQUIRED}
    for name in ["Tim", "Mia", "Ken", "Manager"]:
        rows["users"].append(dict(username=name, password=hash_password(password),
                                  role="Leader" if name == "Manager" else "Member", recruit=1))
    for i, (name, stage, action, days, fyc) in enumerate([
        ("陳先生", "Fact finding", "致電確認家庭保障預算", -2, 14500),
        ("Janice Wong", "落 Sales Kit", "傳送醫療保障方案，約實下次見面", 0, 28100),
        ("梁小姐", "見經理", "確認面談時間及準備履歷", 0, 0),
        ("Peter Lau", "3Q", "討論退休現金流規劃", 1, 18200),
        ("林太", "Closing", "核對投保文件", 3, 18900),
        ("陳先生", "落 concept", "整理教育基金選項", 6, 8600),
        ("何先生", "Closing", "確認細節", 0, 6400),
    ], 1):
        updated = today - timedelta(days=16 if i == 2 else 3)
        base = dict(id=str(i), username="Mia" if i == 7 else "Tim", customer_id=f"customer-{i}",
                    case_id=f"demo-{i}", updated_at=updated)
        rows["prospects"].append(dict(**base, name=name, list_type="sales" if fyc else "recruit", fyc=fyc))
        rows["followups"].append(dict(**base, track="做數" if fyc else "招募", person=name, stage=stage,
                                      status="open", next_date=today+timedelta(days=days),
                                      next_action=action, created_at=updated, outcome="已約下次見面"))
    for i, kind in enumerate(["見面 (1分)", "傾保險 (2分)"], 1):
        rows["activities"].append(dict(username="Tim", id=f"a{i}", date=today,
                                       type=kind, points=i, customer_id="customer-1", case_id="demo-1"))
    for month, amount in [(today.strftime("%Y-%m"), 38650), ("YTD", 318600), ("MDRT_2027", 353200)]:
        rows["monthly_fyc"].append(dict(username="Tim", month=month, amount=amount))
    for sheet, records in rows.items():
        with (root / f"{sheet}.csv").open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=SHEET_SCHEMAS[sheet])
            writer.writeheader()
            writer.writerows(records)


if __name__ == "__main__":
    params = conninfo_to_dict(dsn())
    if params.get("dbname") != "m2demo" or not (
        params.get("host") in ("localhost", "127.0.0.1") or params.get("host", "").startswith("/")
    ):
        raise SystemExit("Use a local m2demo database only")
    password = os.environ.get("M2_DEMO_PASSWORD", "")
    if len(password) < 12:
        raise SystemExit("Set a temporary M2_DEMO_PASSWORD (12+ characters)")
    with TemporaryDirectory() as folder:
        generate(Path(folder), password)
        transfer.apply(transfer.Snapshot(Path(folder)))
