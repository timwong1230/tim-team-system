"""System health checks for the Leader 「系統狀態」 page."""

from __future__ import annotations

import time
from typing import Any

from tt_core import cache_store

STALE_WARN_SEC = 6 * 3600


def _fmt_age(sec: float | None) -> str:
    if sec is None:
        return "未有"
    sec = max(0, int(sec))
    if sec < 90:
        return f"{sec} 秒前"
    if sec < 5400:
        return f"{sec // 60} 分鐘前"
    if sec < 172800:
        return f"{sec // 3600} 小時前"
    return f"{sec // 86400} 日前"


def cache_freshness(sheet_names: list[str], *, now: float | None = None) -> list[dict[str, Any]]:
    now = time.time() if now is None else now
    meta = cache_store.get_status().get("sheets", {})
    rows = []
    for name in sheet_names:
        m = meta.get(name) or {}
        saved = m.get("saved_at")
        age = (now - float(saved)) if saved else None
        if age is None:
            level = "missing"
        elif age > STALE_WARN_SEC or m.get("source") not in (None, "sheets"):
            level = "warn"
        else:
            level = "ok"
        rows.append(
            {
                "sheet": name,
                "rows": int(m.get("rows") or 0),
                "source": m.get("source") or "—",
                "age_sec": age,
                "age": _fmt_age(age),
                "level": level,
            }
        )
    return rows


def last_error() -> dict[str, Any] | None:
    meta = cache_store._read_meta()
    err = meta.get("_last_error")
    if not err:
        return None
    return {"detail": err.get("detail", ""), "age": _fmt_age(time.time() - float(err.get("at") or 0))}


def sheets_probe() -> dict[str, Any]:
    """Live round-trip to Google Sheets (slow path; run on demand)."""
    from tt_core import db

    started = time.time()
    if not db._credentials_dict():
        return {"ok": False, "detail": "未設定 Google service account（st.secrets service_account 或 GSPREAD_KEY）", "ms": 0}
    try:
        sh = db.get_spreadsheet()
        if not sh:
            return {"ok": False, "detail": f"開唔到試算表「{db.SPREADSHEET_NAME}」", "ms": int((time.time() - started) * 1000)}
        titles = [w.title for w in sh.worksheets()]
        missing = [s for s in db.CORE_SHEETS if s not in titles]
        ms = int((time.time() - started) * 1000)
        detail = f"連線正常，{len(titles)} 張工作表，{ms} ms"
        if missing:
            detail += f"；缺少：{', '.join(missing)}"
        return {"ok": not missing, "detail": detail, "ms": ms}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": f"連線錯誤：{e}"[:300], "ms": int((time.time() - started) * 1000)}


def config_checks() -> list[dict[str, Any]]:
    from tt_core import db

    out = [
        {
            "name": "Google Sheets 憑證",
            "ok": bool(db._credentials_dict()),
            "detail": "已設定" if db._credentials_dict() else "未設定 service_account",
        }
    ]
    try:
        from tt_core import coach_tim

        ok = coach_tim.llm_configured()
        out.append(
            {
                "name": "AI Tim 語言模型",
                "ok": ok,
                "detail": f"使用 {coach_tim.llm_provider()}" if ok else "未設定 API key（AI Tim 會用離線答案）",
            }
        )
    except Exception as e:  # noqa: BLE001
        out.append({"name": "AI Tim 語言模型", "ok": False, "detail": str(e)[:200]})
    return out
