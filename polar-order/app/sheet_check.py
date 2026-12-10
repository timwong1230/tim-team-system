"""Every morning, check yesterday's Daily_Sales row in the Finance sheet
against the system and email Tim when they disagree."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .alerts import email_config_gap, send_alert
from .db import connect
from .paths import DATA_DIR
from .pricing import business_date
from .reports import build_daily_sales_sheet_row, daily_sales_report, monthly_sales_report
from .sheets_sync import (
    DAILY_SALES_HEADERS,
    format_sheets_error,
    read_daily_sales_row,
    sheets_configured,
    upsert_daily_sales_row,
)

HK = ZoneInfo("Asia/Hong_Kong")
STATUS_FILE = DATA_DIR / "sheet_check.json"
CHECK_HOUR = 6
CHECK_EVERY_SECONDS = 1800
TOLERANCE = 0.5
COMPARE_FIELDS = tuple(h for h in DAILY_SALES_HEADERS if h not in ("business_date", "synced_at"))


def sheet_check_enabled() -> bool:
    return os.getenv("POLAR_SHEET_CHECK_ENABLED", "1").strip() != "0" and sheets_configured()


def expected_daily_sales_row(biz: date) -> tuple[dict[str, Any], int]:
    """(Daily_Sales row the system would write for ``biz``, session count)."""
    conn = connect()
    try:
        daily = daily_sales_report(conn, biz)
        monthly = monthly_sales_report(conn, biz.year, biz.month)
    finally:
        conn.close()
    row = build_daily_sales_sheet_row(
        business_date=biz,
        by_payment_method=daily["by_payment_method"],
        claims_total=float(daily["claims_total"]),
        daily_sales=float(daily["gross_sales"]),
        cash_tilt=float(daily["cash_tilt"]),
        monthly_total=float(monthly["gross_sales"]),
    )
    return row, int(daily.get("session_count") or 0)


def _num(val: Any) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val or "").replace("$", "").replace(",", "").strip()
    try:
        return float(text) if text else 0.0
    except ValueError:
        return float("nan")


def compare_rows(expected: dict[str, Any], actual: dict[str, Any]) -> list[dict[str, Any]]:
    diffs = []
    for field in COMPARE_FIELDS:
        want = float(expected.get(field) or 0)
        got = _num(actual.get(field))
        if got != got or abs(got - want) > TOLERANCE:
            diffs.append({"field": field, "system": want, "sheet": actual.get(field)})
    return diffs


def check_day(biz: date, *, fix_missing: bool = True) -> dict[str, Any]:
    """Status is one of: ok, closed, fixed, missing, mismatch, error."""
    expected, sessions = expected_daily_sales_row(biz)
    result: dict[str, Any] = {
        "business_date": biz.isoformat(),
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "diffs": [],
    }
    try:
        actual = read_daily_sales_row(biz.isoformat())
        if actual is None:
            if sessions == 0 and float(expected["Daily Sales"]) == 0:
                result["status"] = "closed"
            elif fix_missing:
                written = upsert_daily_sales_row(expected)
                result["status"] = "fixed"
                result["sheet_row"] = written.get("sheet_row")
            else:
                result["status"] = "missing"
        else:
            result["sheet_row"] = actual.get("sheet_row")
            result["diffs"] = compare_rows(expected, actual)
            result["status"] = "mismatch" if result["diffs"] else "ok"
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["error"] = format_sheets_error(exc)
    return result


def _money(val: Any) -> str:
    n = _num(val)
    return f"${n:,.0f}" if n == n else repr(val)


def alert_text(result: dict[str, Any]) -> tuple[str, str]:
    biz = result["business_date"]
    status = result["status"]
    lines = [f"Polar Finance sheet check for business day {biz}.", ""]
    if status == "fixed":
        subject = f"Polar sheet: {biz} was missing, added automatically"
        lines.append(
            f"Daily_Sales had no row for {biz}, so the system added it "
            f"(row {result.get('sheet_row')}). Nothing else to do."
        )
    elif status == "missing":
        subject = f"Polar sheet: {biz} is missing"
        lines.append(f"Daily_Sales has no row for {biz}.")
    elif status == "mismatch":
        subject = f"Polar sheet: {biz} does not match the system"
        lines.append(f"Daily_Sales row {result.get('sheet_row')} differs from the system:")
        lines.append("")
        for d in result["diffs"]:
            lines.append(f"  {d['field']}: sheet {_money(d['sheet'])}, system {_money(d['system'])}")
        lines += [
            "",
            "Usually a bill was closed or edited after the night's sync.",
            "If the system numbers are right, open Staff > Reports for that day",
            "and press \"Use system numbers\" in the Sheet check section.",
        ]
    else:
        subject = f"Polar sheet: could not check {biz}"
        lines.append(f"The check could not read the sheet: {result.get('error')}")
    return subject, "\n".join(lines) + "\n"


def needs_alert(result: dict[str, Any]) -> bool:
    return result.get("status") in ("fixed", "missing", "mismatch", "error")


def last_sheet_check() -> dict[str, Any] | None:
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run_sheet_check(biz: date, *, send_email: bool = True) -> dict[str, Any]:
    previous = last_sheet_check() or {}
    result = check_day(biz)
    result["email_sent"] = False
    already_told = (
        previous.get("business_date") == result["business_date"]
        and previous.get("status") == result["status"]
        and previous.get("email_sent")
    )
    if already_told:
        result["email_sent"] = True
    elif send_email and needs_alert(result):
        subject, body = alert_text(result)
        sent, err = send_alert(subject, body)
        result["email_sent"] = sent
        if err:
            result["email_error"] = err
    elif needs_alert(result):
        result["email_error"] = email_config_gap()
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def day_to_check(now: datetime | None = None) -> date:
    """The business day that has just ended (2pm → 2am)."""
    now = (now or datetime.now(HK)).astimezone(HK)
    return business_date(now - timedelta(hours=CHECK_HOUR))


def sheet_check_due(now: datetime | None = None) -> bool:
    now = (now or datetime.now(HK)).astimezone(HK)
    if not (CHECK_HOUR <= now.hour < 14):
        return False
    last = last_sheet_check() or {}
    target = day_to_check(now).isoformat()
    if last.get("business_date") == target:
        return last.get("status") == "error"
    return last.get("business_date", "") < target


async def sheet_check_loop() -> None:
    while True:
        try:
            if sheet_check_due():
                await asyncio.to_thread(run_sheet_check, day_to_check())
        except Exception:  # noqa: BLE001 — never take the web server down
            pass
        await asyncio.sleep(CHECK_EVERY_SECONDS)
