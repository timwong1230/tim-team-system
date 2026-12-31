"""TIM TEAM System — activity + performance hub."""
# redeploy_marker: force Streamlit Cloud restart 2026-10-21T13:06Z


from __future__ import annotations

import base64
import datetime
import re
import sys
import urllib.parse
from pathlib import Path

# Streamlit Cloud: ensure project root is on sys.path
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from tt_core.constants import (
    ACTIVITY_TYPES,
    CHALLENGE_YEAR,
    MDRT_FIRST_PRIZE,
    MDRT_PRIOR_SETTING_KEY,
    MDRT_TARGET,
    encode_prior_mdrt,
    is_prior_mdrt,
    Q1_TARGET,
    Q1_VA_PRIZE,
    RECRUIT_ACTIVITY_TYPES,
    RECRUIT_BONUS_TABLE,
    RECRUIT_NEW_JOINER_MIN_POLICIES,
    RECRUIT_STAGES,
    RECRUIT_YEAR_TARGET,
    recruit_challenge_bonus,
    SALES_ACTIVITY_TYPES,
    SALES_STAGES,
    TRACK_RECRUIT,
    TRACK_SALES,
    WEEKLY_MIN_ACTS,
    WEEKLY_PENALTY,
)
from tt_core.data import (
    add_act,
    add_pipeline_checkin,
    check_notifications,
    get_activity_style,
    get_all_act,
    get_coach_member_pack,
    get_data,
    get_due_followups,
    get_last_week_data,
    get_member_snapshot,
    get_note_template,
    get_q1_data,
    load_prior_mdrt_names,
    get_stuck_cases,
    get_team_coach_overview,
    get_team_users,
    get_upcoming_followups,
    get_weekly_data,
    is_guest_account,
    member_home_metrics,
    weekly_activity_shortfall,
    last_iris_sync,
    login,
    mark_followup_done,
    proc_img,
    upd_fyc,
    upd_rec,
    update_avt,
)

try:
    from tt_core.data import scrub_notification_session_state
except Exception:

    def scrub_notification_session_state():
        pending = st.session_state.get("_notif_pending_payload")
        if pending is not None and not isinstance(pending, list):
            st.session_state["_notif_pending_payload"] = None
from tt_core.db import (
    connection_banner_state,
    init_db_gs,
    read_data,
    run_query_gs,
    warm_cache,
    warm_home_cache,
)
from tt_core.page_loader import load_pages

# Inline fallbacks — Streamlit Cloud may cache an older tt_core.data without
# quarterly helpers / miss tt_core.quarterly_offers on a partial reboot.
_QUARTERS_FALLBACK = {
    "Q1": {"label": "第一季", "period": "1月 – 3月", "months": (1, 2, 3)},
    "Q2": {"label": "第二季", "period": "4月 – 6月", "months": (4, 5, 6)},
    "Q3": {"label": "第三季", "period": "7月 – 9月", "months": (7, 8, 9)},
    "Q4": {"label": "第四季", "period": "10月 – 12月", "months": (10, 11, 12)},
}


def _quarterly_mod():
    try:
        import tt_core.quarterly_offers as m

        return m
    except Exception:
        return None


def _quarters_map() -> dict:
    m = _quarterly_mod()
    return getattr(m, "QUARTERS", None) or _QUARTERS_FALLBACK


def _current_quarter_key() -> str:
    m = _quarterly_mod()
    fn = getattr(m, "current_quarter_key", None) if m else None
    if callable(fn):
        try:
            return str(fn())
        except Exception:
            pass
    month = datetime.date.today().month
    if month <= 3:
        return "Q1"
    if month <= 6:
        return "Q2"
    if month <= 9:
        return "Q3"
    return "Q4"


def get_quarterly_offer_items(quarter: str, kind: str) -> list[dict]:
    """Prefer tt_core.data; fall back to sheet + quarterly_offers if Cloud is stale."""
    try:
        import tt_core.data as d

        fn = getattr(d, "get_quarterly_offer_items", None)
        if callable(fn):
            return list(fn(quarter, kind) or [])
    except Exception:
        pass

    q = str(quarter or "").strip().upper()
    k = str(kind or "").strip().lower()
    if k not in {"customer", "agent"}:
        return []
    try:
        df = read_data("quarterly_offers")
        if df is not None and not df.empty and "quarter" in df.columns:
            work = df.copy()
            work["quarter"] = work["quarter"].astype(str).str.strip().str.upper()
            work["kind"] = work["kind"].astype(str).str.strip().str.lower()
            hit = work[(work["quarter"] == q) & (work["kind"] == k)]
            if not hit.empty:
                rows = []
                for _, r in hit.iterrows():
                    title = str(r.get("title", "") or "").strip()
                    if not title:
                        continue
                    rows.append(
                        {
                            "id": r.get("id", ""),
                            "title": title,
                            "detail": str(r.get("detail", "") or "").strip(),
                            "note": str(r.get("note", "") or "").strip(),
                            "sort": int(pd.to_numeric(r.get("sort", 0), errors="coerce") or 0),
                        }
                    )
                if rows:
                    return sorted(rows, key=lambda x: x["sort"])
    except Exception:
        pass

    m = _quarterly_mod()
    default_items = getattr(m, "default_items", None) if m else None
    if callable(default_items):
        try:
            return list(default_items(q, k) or [])
        except Exception:
            return []
    return []


def _legacy_list_to_catalog(items: list, *, kind: str) -> dict:
    """Convert old title/detail card list into one table section."""
    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "") or "").strip()
        if not title:
            continue
        rows.append(
            [
                title,
                str(item.get("detail", "") or "").strip(),
                str(item.get("note", "") or "").strip(),
            ]
        )
    if not rows:
        return {"banner": "", "footnote": "", "sections": []}
    label = "客戶優惠" if kind == "customer" else "營業員獎賞"
    return {
        "banner": "",
        "footnote": "",
        "sections": [
            {
                "title": label,
                "columns": ["項目", "詳情", "備註"],
                "rows": rows,
            }
        ],
    }


def get_quarterly_catalog(quarter: str, kind: str) -> dict:
    """Table catalog with lazy fallbacks for Streamlit Cloud cache lag."""
    empty = {"banner": "", "footnote": "", "sections": []}
    q = str(quarter or "").strip().upper()
    k = str(kind or "").strip().lower()
    if k not in {"customer", "agent"}:
        return empty

    # 1) Prefer tt_core.data helper when present and non-empty
    try:
        import tt_core.data as d

        fn = getattr(d, "get_quarterly_catalog", None)
        if callable(fn):
            cat = fn(q, k)
            if isinstance(cat, dict) and (cat.get("sections") or []):
                return cat
    except Exception:
        pass

    m = _quarterly_mod()
    from_flat = getattr(m, "catalog_from_flat_items", None) if m else None
    default_catalog = getattr(m, "default_catalog", None) if m else None

    # 2) Sheet override only when there are real titled rows
    try:
        df = read_data("quarterly_offers")
        if df is not None and not df.empty and "quarter" in df.columns:
            work = df.copy()
            work["quarter"] = work["quarter"].astype(str).str.strip().str.upper()
            work["kind"] = work["kind"].astype(str).str.strip().str.lower()
            hit = work[(work["quarter"] == q) & (work["kind"] == k)]
            sheet_items = []
            for _, r in hit.iterrows():
                title = str(r.get("title", "") or "").strip()
                if not title:
                    continue
                sheet_items.append(
                    {
                        "title": title,
                        "detail": str(r.get("detail", "") or "").strip(),
                        "note": str(r.get("note", "") or "").strip(),
                        "section": str(r.get("section", "") or "").strip(),
                        "sort": int(pd.to_numeric(r.get("sort", 0), errors="coerce") or 0),
                    }
                )
            if sheet_items and callable(from_flat):
                cat = from_flat(sheet_items, kind=k)
                if cat.get("sections"):
                    return cat
            if sheet_items:
                return _legacy_list_to_catalog(sheet_items, kind=k)
    except Exception:
        pass

    # 3) New catalog API
    if callable(default_catalog):
        try:
            cat = default_catalog(q, k)
            if isinstance(cat, dict) and (cat.get("sections") or []):
                return cat
        except Exception:
            pass

    # 4) Direct DEFAULT_CATALOG / legacy DEFAULT_OFFERS on the module
    if m is not None:
        try:
            catalog_root = getattr(m, "DEFAULT_CATALOG", None) or getattr(m, "DEFAULT_OFFERS", None)
            block = (catalog_root or {}).get(q, {}).get(k)
            if isinstance(block, dict) and (block.get("sections") or []):
                return {
                    "banner": str(block.get("banner", "") or ""),
                    "footnote": str(block.get("footnote", "") or ""),
                    "sections": list(block.get("sections") or []),
                }
            if isinstance(block, dict) and isinstance(block.get("customer"), list):
                pass
            # Legacy: DEFAULT_OFFERS[Q4][customer] was a list of cards
            if isinstance(block, list) and block:
                return _legacy_list_to_catalog(block, kind=k)
            # Even older nested shape {"customer": [...]} already handled above
            if isinstance(catalog_root, dict):
                legacy = catalog_root.get(q, {})
                if isinstance(legacy, dict) and isinstance(legacy.get(k), list):
                    return _legacy_list_to_catalog(legacy.get(k), kind=k)
        except Exception:
            pass

    return empty


def add_quarterly_offer(
    quarter: str, kind: str, title: str, detail: str, note: str = "", sort: int = 0
) -> bool:
    try:
        import tt_core.data as d

        fn = getattr(d, "add_quarterly_offer", None)
        if callable(fn):
            return bool(fn(quarter, kind, title, detail, note, sort))
    except Exception:
        pass
    # Direct Sheets write if data helper missing on stale Cloud cache
    return bool(
        run_query_gs(
            "INSERT",
            "quarterly_offers",
            {
                "quarter": str(quarter).strip().upper(),
                "kind": str(kind).strip().lower(),
                "title": str(title or "").strip(),
                "detail": str(detail or "").strip(),
                "note": str(note or "").strip(),
                "sort": int(sort or 0),
                "updated_at": str(datetime.datetime.now()),
            },
        )
    )


def delete_quarterly_offer(row_id) -> bool:
    if row_id is None or str(row_id).strip() == "":
        return False
    try:
        import tt_core.data as d

        fn = getattr(d, "delete_quarterly_offer", None)
        if callable(fn):
            return bool(fn(row_id))
    except Exception:
        pass
    return bool(run_query_gs("DELETE", "quarterly_offers", row_id=row_id))


def get_team_sc(fallback: float = 0.0) -> float:
    """Leader Team SC from system_settings — no extra module imports at call time."""
    try:
        df = read_data("system_settings")
        if df is None or df.empty or "key" not in df.columns:
            return float(fallback or 0)
        hit = df[df["key"].astype(str) == "team_sc"]
        if hit.empty:
            return float(fallback or 0)
        raw = str(hit.iloc[0].get("value", "") or "").strip()
        if not raw:
            return float(fallback or 0)
        return float(
            raw.replace(",", "").replace("$", "").replace("HK$", "").replace(" ", "")
        )
    except Exception:
        return float(fallback or 0)


def set_team_sc(amount: float) -> bool:
    try:
        value = str(float(amount))
        now = str(datetime.datetime.now())
        df = read_data("system_settings")
        if df is not None and not df.empty and "key" in df.columns:
            hit = df[df["key"].astype(str) == "team_sc"]
            if (
                not hit.empty
                and "id" in df.columns
                and str(hit.iloc[0].get("id", "")).strip()
            ):
                return bool(
                    run_query_gs(
                        "UPDATE",
                        "system_settings",
                        {"value": value, "updated_at": now},
                        row_id=hit.iloc[0]["id"],
                    )
                )
        return bool(
            run_query_gs(
                "INSERT",
                "system_settings",
                {"key": "team_sc", "value": value, "updated_at": now},
            )
        )
    except Exception:
        return False


# Inline key — avoid late ImportError if Cloud caches an older constants.py
_MDRT_PROGRESS_MONTH = "MDRT_2027"


def get_mdrt_progress_map() -> dict[str, float]:
    """Per-member 2027 MDRT temporary progress (plan bonus + other credit)."""
    try:
        fyc_df = read_data("monthly_fyc")
        if fyc_df is None or fyc_df.empty or "amount" not in fyc_df.columns:
            return {}
        fyc_df = fyc_df.copy()
        fyc_df["month"] = fyc_df["month"].astype(str).str.strip()
        fyc_df["amount"] = pd.to_numeric(fyc_df["amount"], errors="coerce").fillna(0)
        rows = fyc_df[fyc_df["month"] == _MDRT_PROGRESS_MONTH]
        if rows.empty:
            return {}
        grouped = rows.groupby("username")["amount"].max()
        return {str(k).strip(): float(v) for k, v in grouped.items()}
    except Exception:
        return {}


def lookup_mdrt_progress(username: str, progress_map: dict[str, float] | None = None) -> float:
    """Same amount Leaderboard uses for a member (MDRT_2027), case-insensitive."""
    if progress_map is None:
        progress_map = get_mdrt_progress_map()
    key = str(username or "").strip()
    if not key:
        return 0.0
    if key in progress_map:
        return float(progress_map[key])
    lower = {str(k).strip().lower(): float(v) for k, v in progress_map.items()}
    return float(lower.get(key.lower(), 0.0))


def mdrt_card_metrics(username: str, progress_map: dict[str, float] | None = None) -> dict:
    """Home / Leaderboard shared MDRT progress, % and 尚欠."""
    progress = lookup_mdrt_progress(username, progress_map)
    target = float(MDRT_TARGET) if MDRT_TARGET else 0.0
    pct = min(progress / target * 100, 100.0) if target else 0.0
    remaining = max(target - progress, 0.0)
    met = target > 0 and progress >= target
    return {
        "mdrt_progress": progress,
        "mdrt_pct": pct,
        "mdrt_remaining": remaining,
        "mdrt_met": met,
    }


def set_mdrt_progress(username: str, amount: float) -> None:
    upd_fyc(username, _MDRT_PROGRESS_MONTH, float(amount), source="mdrt_progress")


def _iris():
    """Lazy-load iris module so login/home still boots if Cloud has a stale cache."""
    import tt_core.iris as m

    return m


_IRIS_UPLOAD_MAX_BYTES = 8 * 1024 * 1024  # 8MB — Cloud free tier OOM → sticky Oh-no
_FORMS_UPLOAD_MAX_BYTES = 8 * 1024 * 1024


def _bytes_from_upload(uploaded, *, max_bytes: int) -> tuple[bytes, str]:
    """Read uploader bytes safely; refuse oversized files before they kill Cloud."""
    name = str(getattr(uploaded, "name", "") or "upload.bin")
    raw = b""
    try:
        if hasattr(uploaded, "getvalue"):
            raw = uploaded.getvalue()
        else:
            raw = uploaded.read()
    except Exception as e:
        raise ValueError(f"讀取檔案失敗：{e}") from e
    if not raw:
        raise ValueError("檔案係空嘅")
    if len(raw) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        raise ValueError(f"檔案太大（上限 {mb:.0f}MB）。請壓縮或用 Drive 同步。")
    return raw, name


def _json_safe_cell(v):
    """Convert one cell to a session_state-safe scalar."""
    try:
        if v is None:
            return None
        if isinstance(v, (bool, str)):
            return v
        if isinstance(v, int) and not isinstance(v, bool):
            return int(v)
        if isinstance(v, float):
            return None if pd.isna(v) else float(v)
        if hasattr(v, "item"):
            try:
                return _json_safe_cell(v.item())
            except Exception:
                pass
        # pandas NA / NaT
        try:
            if pd.isna(v):
                return None
        except Exception:
            pass
        return str(v)
    except Exception:
        return None


def _store_iris_preview(preview) -> None:
    """Persist iris preview as plain rows — never a DataFrame (Cloud Oh-no risk)."""
    st.session_state.pop("_iris_last_preview", None)  # drop legacy DF key
    if preview is None or getattr(preview, "empty", True):
        st.session_state["_iris_last_preview_rows"] = []
        return
    rows: list[dict] = []
    try:
        for rec in preview.to_dict("records"):
            rows.append({str(k): _json_safe_cell(v) for k, v in rec.items()})
    except Exception:
        rows = []
    st.session_state["_iris_last_preview_rows"] = rows


def _load_iris_preview():
    """Rebuild preview DataFrame from plain session rows (or clear legacy DF)."""
    legacy = st.session_state.get("_iris_last_preview")
    if legacy is not None:
        st.session_state.pop("_iris_last_preview", None)
        if hasattr(legacy, "to_dict"):
            try:
                _store_iris_preview(legacy)
            except Exception:
                pass
    rows = st.session_state.get("_iris_last_preview_rows")
    if not isinstance(rows, list) or not rows:
        return None
    try:
        return pd.DataFrame(rows)
    except Exception:
        return None


def _is_dataframe_like(obj) -> bool:
    try:
        return hasattr(obj, "to_dict") and hasattr(obj, "empty") and hasattr(obj, "columns")
    except Exception:
        return False


def _scrub_dataframe_session_keys() -> None:
    """Remove DataFrame payloads that OOM / hard-crash Streamlit Cloud."""
    try:
        scrub_notification_session_state()
    except Exception:
        st.session_state.pop("_notif_pending_payload", None)
    legacy = st.session_state.get("_iris_last_preview")
    if legacy is not None and not isinstance(legacy, list):
        st.session_state.pop("_iris_last_preview", None)
        if _is_dataframe_like(legacy) and not getattr(legacy, "empty", True):
            try:
                _store_iris_preview(legacy)
            except Exception:
                st.session_state["_iris_last_preview_rows"] = []
    # Drop every backup_* / accidental DF left by older builds
    for key in list(st.session_state.keys()):
        try:
            val = st.session_state.get(key)
            if str(key).startswith("backup_") or _is_dataframe_like(val):
                del st.session_state[key]
        except Exception:
            try:
                st.session_state.pop(key, None)
            except Exception:
                pass


def _iris_call(name: str, *args, **kwargs):
    """Call an iris helper; raise a clear error if Cloud still has a stale module."""
    import inspect

    m = _iris()
    fn = getattr(m, name, None)
    if fn is None:
        raise AttributeError(
            f"系統未更新完（缺少 {name}）。請去 Streamlit Manage app → Reboot 後再試。"
        )
    try:
        sig = inspect.signature(fn)
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            return fn(*args, **kwargs)
        allowed = set(sig.parameters)
        # drop bound 'self' if present
        allowed.discard("self")
        filtered = {k: v for k, v in kwargs.items() if k in allowed}
        # positional overflow if old signature is shorter
        params = [
            p
            for p in sig.parameters.values()
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        ]
        max_pos = len(params)
        if max_pos and len(args) > max_pos:
            args = args[:max_pos]
        return fn(*args, **filtered)
    except (TypeError, ValueError):
        # Last resort: positional-only for very old helpers
        return fn(*args)



def _drive():
    """Lazy-load Drive helpers with back-compat for older module shapes."""
    import tt_core.iris_drive as m

    return m


_DAILY_FOLDER_KEY = "iris_drive_folder_id"
_MDRT_FOLDER_KEY = "mdrt_drive_folder_id"

_DAILY_TEMPLATE_CSV = (
    "Agent Name,Agent Code,MTD_Sub_FYC,MTD_Comp_FYC,Month\n"
    "Tim,30947,60000,52000,2026-10\n"
    "Oscar,59164,40000,10000,2026-10\n"
)
_MDRT_TEMPLATE_CSV = (
    "Agent Name,Agent Code,Total Credit eligible for MDRT\n"
    "Tim,30947,398944\n"
    "Oscar,59164,162848\n"
)


def _normalize_folder_id(folder_id: str) -> str:
    folder_id = str(folder_id or "").strip()
    if "/folders/" in folder_id:
        folder_id = folder_id.split("/folders/")[1].split("?")[0].split("/")[0]
    return folder_id


def _get_setting(key: str, default: str = "") -> str:
    try:
        ss_key = f"_setting_{key}"
        if ss_key in st.session_state and str(st.session_state.get(ss_key) or "").strip():
            return str(st.session_state[ss_key]).strip()
    except Exception:
        pass
    try:
        df = read_data("system_settings")
        if df is None or df.empty or "key" not in df.columns:
            return default
        hit = df[df["key"].astype(str) == key]
        if hit.empty:
            return default
        return str(hit.iloc[0].get("value", default) or default).strip()
    except Exception:
        return default


def _set_setting(key: str, value: str) -> bool:
    """Persist setting via db; succeed if Sheets OK or local cache/session has it."""
    value = str(value or "").strip()
    if not value:
        return False
    now = str(datetime.datetime.now())
    try:
        st.session_state[f"_setting_{key}"] = value
    except Exception:
        pass
    try:
        df = read_data("system_settings")
        if df is not None and not df.empty and "key" in df.columns:
            hit = df[df["key"].astype(str) == key]
            if (
                not hit.empty
                and "id" in df.columns
                and str(hit.iloc[0].get("id", "")).strip()
            ):
                run_query_gs(
                    "UPDATE",
                    "system_settings",
                    {"value": value, "updated_at": now},
                    row_id=hit.iloc[0]["id"],
                )
            else:
                run_query_gs(
                    "INSERT",
                    "system_settings",
                    {"key": key, "value": value, "updated_at": now},
                )
        else:
            run_query_gs(
                "INSERT",
                "system_settings",
                {"key": key, "value": value, "updated_at": now},
            )
    except Exception:
        pass
    # Accept session/cache as success so UI works even when Sheets is slow
    return _get_setting(key, "") == value


def get_daily_folder_id() -> str:
    got = _get_setting(_DAILY_FOLDER_KEY, "")
    if got:
        return got
    try:
        d = _drive()
        fn = getattr(d, "get_daily_folder_id", None) or getattr(d, "get_folder_id", None)
        return str(fn() or "") if fn else ""
    except Exception:
        return ""


def get_mdrt_folder_id() -> str:
    got = _get_setting(_MDRT_FOLDER_KEY, "")
    if got:
        return got
    try:
        d = _drive()
        fn = getattr(d, "get_mdrt_folder_id", None)
        return str(fn() or "") if fn else ""
    except Exception:
        return ""


def save_daily_folder_id(folder_id: str) -> bool:
    return _set_setting(_DAILY_FOLDER_KEY, _normalize_folder_id(folder_id))


def save_mdrt_folder_id(folder_id: str) -> bool:
    return _set_setting(_MDRT_FOLDER_KEY, _normalize_folder_id(folder_id))


def sample_daily_template_csv() -> str:
    try:
        fn = getattr(_iris(), "sample_template_csv", None)
        if fn:
            return str(fn())
    except Exception:
        pass
    return _DAILY_TEMPLATE_CSV


def sample_mdrt_template_csv() -> str:
    try:
        fn = getattr(_iris(), "sample_mdrt_template_csv", None)
        if fn:
            return str(fn())
    except Exception:
        pass
    return _MDRT_TEMPLATE_CSV


def mark_daily_file_synced(file_id: str) -> None:
    d = _drive()
    fn = getattr(d, "mark_daily_file_synced", None) or getattr(d, "mark_file_synced", None)
    if fn:
        fn(file_id)


def mark_mdrt_file_synced(file_id: str) -> None:
    d = _drive()
    fn = getattr(d, "mark_mdrt_file_synced", None) or getattr(d, "mark_file_synced", None)
    if fn:
        fn(file_id)


def has_new_inbox_file():
    d = _drive()
    fn = getattr(d, "has_new_inbox_file", None)
    return fn() if fn else None


def list_inbox_files(folder_id: str | None = None, limit: int = 15):
    return _drive().list_inbox_files(folder_id=folder_id, limit=limit)


def download_file(file_id: str) -> bytes:
    return _drive().download_file(file_id)


def service_account_email():
    return _drive().service_account_email()

from tt_core.mobile import (
    go_menu,
    inject_pwa_head,
    is_mobile,
    is_phone,
    is_tablet,
    mobile_top_nav,
    nav_icon,
    nav_title,
    render_install_guide,
)
from tt_core.styles import CUSTOM_CSS

# Inline brand fallbacks — Cloud may cache an older tt_core.branding without page_icon_arg
BRAND_NAME = "TIM TEAM"
BRAND_APP = "TIM TEAM APP"


def page_icon_arg():
    """Prefer a repo path string (fast). Avoid PIL open on every boot — can stall Cloud."""
    from pathlib import Path

    root = Path(__file__).resolve().parent
    for rel in (
        "static/apple-touch-icon.png",
        "static/app_icon_180.png",
        "static/app_icon_512.png",
        "static/app_icon_32.png",
        "static/ace_team_logo.jpg",
    ):
        path = root / rel
        if path.exists():
            return str(path)
    # Public CDN fallback if static/ missing on a stale Cloud image
    return "https://cdn.jsdelivr.net/gh/timwong1230/tim-team-system@main/static/apple-touch-icon.png"


try:
    import tt_core.branding as _brand

    BRAND_NAME = getattr(_brand, "BRAND_NAME", BRAND_NAME) or BRAND_NAME
    BRAND_APP = getattr(_brand, "BRAND_APP", BRAND_APP) or BRAND_APP
except Exception:
    pass

try:
    MOBILE = is_mobile()
except Exception:
    MOBILE = False
try:
    TABLET = is_tablet()
except Exception:
    TABLET = False
try:
    PHONE = is_phone()
except Exception:
    PHONE = bool(MOBILE and not TABLET)
# iPad / tablet: left sidebar menu (not the phone top popover)
SIDEBAR_NAV = (not MOBILE) or TABLET

try:
    st.set_page_config(
        page_title=BRAND_NAME,
        page_icon=page_icon_arg(),
        layout="centered" if PHONE else "wide",
        initial_sidebar_state="collapsed" if PHONE else "expanded",
    )
except Exception:
    try:
        st.set_page_config(page_title=BRAND_NAME, page_icon="🃏")
    except Exception:
        pass
try:
    st.html(CUSTOM_CSS)
except Exception:
    pass
# NOTE: Do NOT call init_db_gs() / inject_pwa_head() before login.
# Those hit Google + heavy JS and left Cloud stuck on a white spinner.


# ─── Auth ────────────────────────────────────────────────────────────────────
HOME_MENU = "🏠 我的主頁"


def _reset_nav_to_home() -> None:
    """Every fresh login lands on 我的主頁 (clear sticky menu widget state)."""
    st.session_state["_menu_choice"] = HOME_MENU
    st.session_state["_nav_pending"] = HOME_MENU
    st.session_state["mobile_top_nav"] = HOME_MENU
    st.session_state["desktop_main_menu"] = HOME_MENU
    for k in (
        "client_tool_pick",
        "recruit_tool_pick",
        "_client_tool",
        "_recruit_tool",
        "_client_tool_force",
        "_recruit_tool_force",
        "_home_weekly_report",
        "_dash_weekly_report",
        "_customer_focus",
        "_ci_case",
        "_ci_operation",
        "_proposal_prefill",
        "prop_last",
        "coach_tim_messages",
        "coach_tim_write_pending",
        "coach_tim_pending",
        "ci_prefill_person",
        "ci_prefill_track",
        "_write_notice",
        "_force_home_once",
    ):
        st.session_state.pop(k, None)


def _do_logout() -> None:
    """Clear login + block browser restore (guest used to bounce back in)."""
    st.session_state["logged_in"] = False
    st.session_state.pop("user", None)
    st.session_state.pop("role", None)
    st.session_state.pop("avatar", None)
    st.session_state.pop("_tt_last_active", None)
    st.session_state.pop("_pw_change_cleared", None)
    st.session_state.pop("_warmed_at", None)
    st.session_state["_tt_logout_block"] = True
    try:
        from tt_core.auth_persist import clear_browser_session

        # hard_reload puts ?tt_out=1 in the real browser URL so restore cannot
        # bounce back after a remount / PWA wake.
        clear_browser_session(hard_reload=True)
    except Exception:
        st.session_state["_tt_logout_block"] = True
        try:
            st.query_params["tt_out"] = "1"
        except Exception:
            pass
    _reset_nav_to_home()
    st.toast("已登出", icon="👋")
    st.rerun()


def _esc_html(s: str) -> str:
    return (
        str(s or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _select_sidebar_page(label: str) -> None:
    st.session_state.update(_menu_choice=label, desktop_main_menu=label, _nav_pending=label)


def _render_sidebar_nav(menu_items: list[str]) -> str:
    """Professional sidebar menu — buttons, never Streamlit radio (no dots)."""
    current = st.session_state.get("_menu_choice") or HOME_MENU
    if current not in menu_items:
        current = HOME_MENU if HOME_MENU in menu_items else (menu_items[0] if menu_items else HOME_MENU)
        st.session_state["_menu_choice"] = current

    sections = {HOME_MENU: "工作空間", "🎁 季度優惠 & 獎賞": "業務資源",
                "👥 帳戶管理": "管理", "👤 設定": "帳戶"}
    with st.container(key="nav_rail", gap=None):
        for idx, label in enumerate(menu_items):
            if label in sections:
                st.html(f'<div class="tt-side-nav-label">{sections[label]}</div>')
            st.button(
                nav_title(label), icon=nav_icon(label), key=f"tt_side_nav_{idx}",
                type="primary" if label == current else "secondary", width="stretch",
                on_click=_select_sidebar_page, args=(label,),
            )
    return current


if "logged_in" not in st.session_state:
    st.session_state["logged_in"] = False

# Always scrub DF session payloads first (even on login page) — Cloud OOM guard
try:
    _scrub_dataframe_session_keys()
except Exception:
    pass

# Restore login after websocket drop / phone tab sleep (cookie + localStorage)
# Idle > 30 min in the token → refuse restore (see tt_core.auth_persist)
if not st.session_state.get("logged_in") or not st.session_state.get("user"):
    try:
        from tt_core.auth_persist import flush_pending_logout_clear, try_restore_session

        flush_pending_logout_clear()
        if try_restore_session():
            _reset_nav_to_home()
            st.rerun()
    except Exception:
        pass

if not st.session_state["logged_in"]:
    try:
        from tt_core.auth_persist import flush_pending_logout_clear

        flush_pending_logout_clear()
    except Exception:
        pass

    def _do_login(u: str, p: str) -> None:
        # Fast path: authenticate against cache/Sheets first — do NOT block on
        # full schema init (that made 「登入」feel stuck before home news).
        d = login(u, p)
        if not d:
            try:
                init_db_gs()
            except Exception:
                pass
            try:
                from tt_core.data import ensure_seed_users

                ensure_seed_users(only=str(u or "").strip() or None)
            except Exception:
                pass
            d = login(u, p)
        if d:
            st.session_state.update(
                {
                    "logged_in": True,
                    "user": d[0][0],
                    "role": d[0][2],
                    "avatar": d[0][5],
                }
            )
            st.session_state.pop("_notif_checked_this_login", None)
            st.session_state.pop("_pw_change_cleared", None)
            st.session_state.pop("_notif_pending_payload", None)
            try:
                from tt_core.auth_persist import persist_browser_session, touch_activity

                touch_activity()
                # Guest is never browser-persisted (logout was bouncing back in)
                if not is_guest_account(str(d[0][0]), str(d[0][2])):
                    persist_browser_session(
                        user=str(d[0][0]),
                        role=str(d[0][2]),
                        avatar=str(d[0][5] or ""),
                    )
            except Exception:
                pass
            _reset_nav_to_home()
            st.rerun()
        else:
            st.error("登入失敗，請檢查帳戶名稱同密碼。")

    with st.container(key="login_shell", gap=None):
        st.html(
            f'<div class="tt-login-art"><div class="tt-wordmark">{_esc_html(BRAND_NAME)}</div>'
            '<h1>M<span>+</span>2</h1><div>活動量管理系統</div></div>'
        )
        with st.container(key="login_fields"):
            st.markdown("## 歡迎返嚟")
            st.caption(f"登入你嘅 {BRAND_NAME} 工作空間")
            with st.form("login_form", border=False):
                u = st.text_input("帳戶名稱", placeholder="輸入登入名稱", key="login_user",
                                  autocomplete="username", icon=":material/person:")
                p = st.text_input("密碼", type="password", placeholder="輸入密碼", key="login_pw",
                                  autocomplete="current-password", icon=":material/lock:")
                submit = st.form_submit_button("登入系統", type="primary", width="stretch")
            if submit:
                if not u.strip() or not p:
                    st.error("請填寫帳戶名稱同密碼。")
                else:
                    with st.spinner("正在登入…"):
                        _do_login(u, p)
            st.caption("忘記密碼？請聯絡 Leader 重設。")
            if MOBILE:
                render_install_guide(compact=True)
    st.stop()


# ─── Logged-in shell ─────────────────────────────────────────────────────────
# Recover broken session (e.g. after a mid-upload crash) instead of Oh-no screen
if not st.session_state.get("user"):
    restored = False
    try:
        from tt_core.auth_persist import try_restore_session

        restored = bool(try_restore_session())
    except Exception:
        restored = False
    if not restored:
        st.session_state["logged_in"] = False
        _reset_nav_to_home()
        st.warning("登入狀態已失效，請重新登入。")
    st.rerun()

# Idle timeout: no interaction for 30 minutes → auto logout
try:
    from tt_core.auth_persist import force_logout_idle, idle_expired, touch_activity

    if idle_expired():
        force_logout_idle()
        _reset_nav_to_home()
        st.toast("已超過 30 分鐘無操作，已自動登出", icon="⏰")
        st.rerun()
    touch_activity(persist=False)
except Exception:
    pass

# AI Tim background job: apply finished answers on ANY page (leave Coach while waiting)
try:
    from tt_core.coach_jobs import get_job, is_running, sync_job_into_session

    _coach_user = str(st.session_state.get("user") or "")
    if _coach_user and sync_job_into_session(_coach_user):
        st.toast("🧠 AI Tim 已答完——返「AI Tim」睇答案", icon="✅")
    elif _coach_user and is_running(_coach_user):
        _j = get_job(_coach_user) or {}
        st.caption(
            f"🧠 AI Tim 背景諗緊：「{str(_j.get('question') or '')[:36]}…」"
            "——你可以繼續用其他版面，完成後會自動出答案。"
        )

        @st.fragment(run_every=3)
        def _poll_aitim_job() -> None:
            if sync_job_into_session(_coach_user):
                st.toast("🧠 AI Tim 已答完——返「AI Tim」睇答案", icon="✅")
                st.rerun()

        _poll_aitim_job()
except Exception:
    pass

# After login only — PWA head inject + Sheets bootstrap (never block the login form)
try:
    inject_pwa_head()
except Exception:
    pass
try:
    init_db_gs()
except Exception:
    pass
try:
    from tt_core.db import flush_pending_writes

    flush_pending_writes(min_interval_sec=60)
except Exception:
    pass

# Drop legacy DataFrame session payloads before any page work (Cloud crash risk)
try:
    _scrub_dataframe_session_keys()
except Exception:
    st.session_state.pop("_notif_pending_payload", None)
    st.session_state.pop("_iris_last_preview", None)

# One-time escape hatch after previous crash / bad menu
# _nav_pending is applied by mobile_top_nav before the phone popover renders.
if st.session_state.get("_force_home_once"):
    _reset_nav_to_home()

# Defer reports, forms, the PDF knowledge base and other off-page data.
try:
    is_leader = st.session_state.get("role") == "Leader"
    is_guest = is_guest_account(
        st.session_state.get("user") or "",
        st.session_state.get("role") or "",
    )
    if not is_guest and not st.session_state.get("_warmed_at"):
        with st.spinner("正在載入今日工作…"):
            warm_home_cache(leader=is_leader)
        st.session_state["_warmed_at"] = True
    try:
        conn = connection_banner_state()
    except Exception:
        conn = {"level": "unknown", "label": "數據狀態未知", "age": None, "raw": {}}
except Exception as e:
    st.session_state.clear()
    st.error(f"啟動失敗，已重置登入：{e}")
    st.info("請重新登入。若仍然 Oh no：右下角紅色 Manage app → ⋮ → Reboot app。")
    st.stop()

# Starter (1234) or Leader-issued temporary password → must set a new one first.
if not st.session_state.get("_pw_change_cleared"):
    try:
        from tt_core.accounts import needs_password_change

        _must_change_pw = needs_password_change(
            str(st.session_state.get("user") or ""), str(st.session_state.get("role") or "")
        )
    except Exception:
        _must_change_pw = False
    if _must_change_pw:
        from tt_core.accounts import change_password
        from tt_core.passwords import validate_new_password

        _pl, _pc, _pr = st.columns([1, 1.4, 1]) if not MOBILE else (None, st.container(), None)
        with _pc:
            st.markdown("### 🔐 請先設定你自己嘅密碼")
            st.caption("你而家用緊預設／臨時密碼。為咗保護團隊同客戶資料，請設定新密碼先可以繼續。")
            with st.form("force_pw_change"):
                _new_pw = st.text_input("新密碼（最少 6 個字）", type="password")
                _new_pw2 = st.text_input("再輸入一次", type="password")
                _submit = st.form_submit_button("確認更改", type="primary", use_container_width=True)
            if _submit:
                _err = validate_new_password(st.session_state["user"], _new_pw, _new_pw2)
                if _err:
                    st.error(_err)
                else:
                    change_password(st.session_state["user"], _new_pw)
                    st.session_state["_pw_change_cleared"] = True
                    st.toast("密碼已更新", icon="✅")
                    st.rerun()
            if st.button("登出", key="force_pw_logout"):
                _do_logout()
        st.stop()
    st.session_state["_pw_change_cleared"] = True

# Sales / recruit tools live under hubs so mobile top-nav stays short.
CLIENT_TOOLS_MENU = "🧰 客戶工具"
CLIENT_TOOL_LABELS = [
    "📋 計劃書",
    "🩺 常見疾病核保",
    "💹 收入／支出 T-Account",
    "🛡️ 保障缺口",
    "🏥 醫療融資計算機",
    "🏦 保費融資計算機",
]
RECRUIT_TOOLS_MENU = "🎯 招募工具"
RECRUIT_TOOL_LABELS = [
    "🆚 保險公司新人 Package 對比",
]
_LEGACY_CLIENT_TOOL_MAP = {label: label for label in CLIENT_TOOL_LABELS}
_LEGACY_RECRUIT_TOOL_MAP = {label: label for label in RECRUIT_TOOL_LABELS}

if is_guest:
    # Trial account: client tools only — no team 打卡／業績／招募 surfaces
    menu_items = [
        "🏠 我的主頁",
        "🧠 AI Tim",
        "🎁 季度優惠 & 獎賞",
        "📁 常用表格",
        CLIENT_TOOLS_MENU,
        "👤 設定",
    ]
else:
    menu_items = [
        "🏠 我的主頁",
        "🧠 AI Tim",
        "📊 團隊 Dashboard",
        "👤 客戶中心",
        "📋 準客戶名單",
        "🗂️ 在保客戶",
        "📝 打卡 Check-in",
        "🏅 龍虎榜",
        "🎁 季度優惠 & 獎賞",
        "📁 常用表格",
        CLIENT_TOOLS_MENU,
        RECRUIT_TOOLS_MENU,
    ]
    if is_leader:
        # After Dashboard (index shifts with AI Tim at 1)
        try:
            dash_i = menu_items.index("📊 團隊 Dashboard")
            menu_items.insert(dash_i + 1, "🔄 業績報告同步")
        except ValueError:
            menu_items.insert(3, "🔄 業績報告同步")
        menu_items.append("👥 帳戶管理")
        menu_items.append("🩺 系統狀態")
    menu_items.append("👤 設定")

# Guest bookmarks pointing at ops pages → send home
if is_guest:
    _ops_menus = {
        "👤 客戶中心",
        "📊 團隊 Dashboard",
        "📋 準客戶名單",
        "🗂️ 在保客戶",
        "📝 打卡 Check-in",
        "🏅 龍虎榜",
        "🔄 業績報告同步",
        "🩺 系統狀態",
        "👥 帳戶管理",
        RECRUIT_TOOLS_MENU,
    }
    if st.session_state.get("_menu_choice") in _ops_menus:
        _reset_nav_to_home()
    if st.session_state.get("_nav_pending") in _ops_menus:
        st.session_state["_nav_pending"] = HOME_MENU

# Old bookmarks / session still on a leaf tool → open the right hub
_prev_menu = st.session_state.get("_menu_choice")
if _prev_menu in _LEGACY_CLIENT_TOOL_MAP:
    st.session_state["_menu_choice"] = CLIENT_TOOLS_MENU
    st.session_state["_client_tool"] = _LEGACY_CLIENT_TOOL_MAP[_prev_menu]
    st.session_state["_client_tool_force"] = True
    if st.session_state.get("_nav_pending") == _prev_menu:
        st.session_state["_nav_pending"] = CLIENT_TOOLS_MENU
elif _prev_menu in _LEGACY_RECRUIT_TOOL_MAP:
    st.session_state["_menu_choice"] = RECRUIT_TOOLS_MENU
    st.session_state["_recruit_tool"] = _LEGACY_RECRUIT_TOOL_MAP[_prev_menu]
    st.session_state["_recruit_tool_force"] = True
    if st.session_state.get("_nav_pending") == _prev_menu:
        st.session_state["_nav_pending"] = RECRUIT_TOOLS_MENU

with st.sidebar:
    _name = str(st.session_state["user"])
    _photo = str(st.session_state.get("avatar") or "")
    _avatar = _esc_html(_name[:1].upper())
    if _photo.startswith("data:image/") or (_photo.startswith("https://") and "ui-avatars.com" not in _photo):
        _avatar = f'<img src="{_esc_html(_photo)}" alt="">'
    st.html(
        f'<div class="tt-side-brand"><b>M<span>+</span>2</b><div class="tt-wordmark">{_esc_html(BRAND_NAME)}</div></div>'
        f'<div class="tt-profile"><div class="tt-avatar">{_avatar}</div>'
        f'<strong>{_esc_html(_name)}</strong><small>{_esc_html(st.session_state["role"])}</small></div>'
    )
    # Desktop + iPad: button nav (no radio dots). Phone: top popover.
    menu = st.session_state.get("_menu_choice", menu_items[0])
    if SIDEBAR_NAV:
        menu = _render_sidebar_nav(menu_items)
        st.session_state["_menu_choice"] = menu
        st.session_state["desktop_main_menu"] = menu
    else:
        st.caption("用底部選單切換功能；側欄放設定同登出。")
        render_install_guide(compact=True)

    sync = None if is_guest else last_iris_sync()
    _sync_stamp = f" · 業績 {str(sync.get('synced_at', ''))[:16]}" if sync else ""
    st.html(
        f'<div class="tt-connection" data-status="{conn["level"]}">'
        f'{_esc_html(conn["label"] + _sync_stamp)}</div>'
    )
    if st.button(
        "重新整理數據", icon=":material/refresh:",
        use_container_width=True,
        type="secondary",
        help="強制向 Google Sheets 拉最新數據",
        key="sidebar_refresh",
    ):
        with st.spinner("同步雲端…"):
            warm_cache(force=True)
        st.toast("數據已更新", icon="✅")
        st.rerun()
    if st.button("登出", icon=":material/logout:", use_container_width=True, type="secondary", key="sidebar_logout"):
        _do_logout()

if PHONE:
    with st.container(key="tt-mobile-nav"):
        menu = mobile_top_nav(menu_items, st.session_state.get("_menu_choice"))
        st.session_state["_menu_choice"] = menu

if notice := st.session_state.pop("_write_notice", None):
    st.toast(notice[0], icon=notice[1])

if menu != "📝 打卡 Check-in":
    for _key in ("_ci_case", "_ci_operation", "ci_prefill_person", "ci_prefill_track"):
        st.session_state.pop(_key, None)

if conn["level"] == "degraded":
    st.warning(
        "雲端 Sheets 暫時慢／斷線，而家顯示離線快取數據。"
        "你可以繼續打卡（會先存本機）；連線恢復後按側欄「重新整理數據」。",
        icon="📡",
    )

try:
    from tt_core import write_queue as _wq

    _pending_n = 0 if is_guest else sum(
        1 for item in _wq.pending() if is_leader or item.get("user") == st.session_state["user"]
    )
except Exception:
    _pending_n = 0
    if not is_guest:
        st.warning("未能核對待同步紀錄，請通知 Leader。")
if _pending_n:
    _wc1, _wc2 = st.columns([4, 1])
    with _wc1:
        st.error(
            f"有 {_pending_n} 筆資料未寫入雲端（已暫存本機，連線恢復後自動補寫）。"
            + ("詳情睇「🩺 系統狀態」。" if is_leader else "如持續出現請通知 Leader。"),
            icon="⚠️",
        )
    with _wc2:
        if st.button("立即重試", key="pending_writes_retry", use_container_width=True):
            from tt_core.db import flush_pending_writes

            with st.spinner("補寫中…"):
                _res = flush_pending_writes(force=True) or {}
            if _res.get("failed"):
                st.toast("尚有紀錄未同步，請通知 Leader 核對。", icon="⚠️")
            else:
                st.toast("已全部補寫到雲端", icon="✅")
                st.rerun()

if not is_guest:
    check_notifications(st.session_state["user"])

# Global Iris banner kept light — Admin home has the actionable CTA.
if is_leader and "我的主頁" not in str(menu or ""):
    try:
        if get_daily_folder_id() or get_mdrt_folder_id():
            new_iris = has_new_inbox_file()
            if new_iris:
                kind = new_iris.get("report_kind") or "daily"
                kind_label = "MDRT Progress" if kind == "mdrt" else "Daily Production"
                st.info(
                    f"Drive {kind_label} 有新檔：**{new_iris.get('name')}** — "
                    "主頁或「業績報告同步」可一鍵去同步。",
                    icon="📥",
                )
    except Exception:
        pass


# ─── Pages (m2_pages/*.py) ──────────────────────────────────────────────────
load_pages(globals())


# ─── Router ──────────────────────────────────────────────────────────────────
def _safe_page(label: str, fn):
    try:
        fn()
    except Exception as e:
        # Do not set mobile_top_nav here — phone nav already rendered this run.
        # _force_home_once + _menu_choice sync on the next script start.
        st.session_state["_force_home_once"] = True
        st.session_state["_menu_choice"] = HOME_MENU
        st.error(f"{label} 暫時無法開啟：{e}")
        st.caption("可以撳側欄其他功能，或登出再入。若持續出現請 Reboot app。")
        if st.button("返回主頁", type="primary", key=f"safe_home_{label}"):
            go_menu(HOME_MENU)

if "我的主頁" in menu:
    _safe_page("我的主頁", page_home)
elif "AI Tim" in menu:
    _safe_page("AI Tim", page_coach_tim)
elif menu == "👤 客戶中心" and not is_guest:
    from tt_core.customer_ui import render_customers

    _safe_page("客戶中心", render_customers)
elif "打卡" in menu:
    _safe_page("打卡", page_checkin)
elif "Dashboard" in menu:
    _safe_page("Dashboard", page_dashboard)
elif "業績報告" in menu or "Iris" in menu:
    if is_leader:
        _safe_page("業績報告同步", page_iris_sync)
    else:
        st.warning("只有 Leader 可以同步業績報告")
elif "龍虎榜" in menu:
    _safe_page("龍虎榜", page_performance_leaderboard)
elif "季度優惠" in menu:
    _safe_page("季度優惠", page_quarterly_offers)
elif "常用表格" in menu:
    _safe_page("常用表格", page_common_forms)
elif "客戶工具" in menu:
    _safe_page("客戶工具", page_client_tools)
elif "招募工具" in menu:
    _safe_page("招募工具", page_recruit_tools)
# Legacy leaf routes (session / deep-link) → hub
elif (
    "常見疾病核保" in menu
    or "核保" in menu
    or "T-Account" in menu
    or "收入／支出" in menu
    or "Cashflow" in menu
    or "保障缺口" in menu
    or "醫療融資" in menu
    or "保費融資" in menu
):
    for label in CLIENT_TOOL_LABELS:
        if label in menu or any(bit in menu for bit in label.split() if len(bit) > 1):
            st.session_state["_client_tool"] = label
            st.session_state["_client_tool_force"] = True
            break
    _safe_page("客戶工具", page_client_tools)
elif "保險公司新人" in menu or "Package 對比" in menu:
    for label in RECRUIT_TOOL_LABELS:
        if label in menu or "Package" in menu:
            st.session_state["_recruit_tool"] = label
            st.session_state["_recruit_tool_force"] = True
            break
    _safe_page("招募工具", page_recruit_tools)
elif "準客戶名單" in menu or "Prospect List" in menu:
    _safe_page("準客戶名單", page_prospect_list)
elif "在保客戶" in menu:
    _safe_page("在保客戶", page_client_book)
elif "帳戶管理" in menu:
    if is_leader:
        _safe_page("帳戶管理", page_accounts)
    else:
        st.warning("只有 Leader 可以管理帳戶")
elif "系統狀態" in menu:
    if is_leader:
        _safe_page("系統狀態", page_system_health)
    else:
        st.warning("只有 Leader 可以睇系統狀態")
elif "設定" in menu:
    _safe_page("設定", page_profile)

# Streamlit preserves the main scroll offset even when switching to a different
# page. Keep it for edits and pagination, but start each new page at its title.
if st.session_state.get("_last_rendered_menu") != menu:
    st.session_state["_last_rendered_menu"] = menu
    st.html(
        """<script>
        requestAnimationFrame(() => document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0));
        </script>""",
        unsafe_allow_javascript=True,
    )

# cloud_redeploy_stamp: 2026-10-18T00:55Z
