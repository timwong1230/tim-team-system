"""Turn a quarterly offer / Flash Report PDF into ``quarterly_offers`` sheet rows.

Flow: extract text → parse (AI when a key is configured, otherwise a
product-name heuristic) → Leader reviews/edits → save. Saved rows feed both
the 季度優惠 table and proposal promos (``proposal_offers`` matches the
「項目」 column against product tokens).
"""

from __future__ import annotations

import datetime
import json
import re
from typing import Any

OVERVIEW_TITLE = "推廣期／總覽"
IMPORT_SECTION = "PDF 匯入"


# ── Parsing ──────────────────────────────────────────────────────────────────
def known_products() -> list[tuple[str, list[str]]]:
    """(display name, match tokens) for every product we can attach to proposals."""
    from tt_core.proposal_offers import PRODUCT_OFFER_TOKENS
    from tt_core.quarterly_offers import DEFAULT_CATALOG

    seen: dict[str, list[str]] = {}
    for q in DEFAULT_CATALOG.values():
        for sec in (q.get("customer") or {}).get("sections") or []:
            for row in sec.get("rows") or []:
                name = str(row[0] if row else "").strip()
                if not name:
                    continue
                toks = [t for ts in PRODUCT_OFFER_TOKENS.values() for t in ts if t in name]
                seen.setdefault(name, toks or [name])
    covered = {t for toks in seen.values() for t in toks}
    for toks in PRODUCT_OFFER_TOKENS.values():
        if not any(t in covered for t in toks):
            seen.setdefault(toks[0], list(toks))
    return list(seen.items())


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def find_banner(text: str) -> str:
    m = re.search(r"推廣期\s*[：:]\s*([^\n]{6,80})", text)
    return _squash(m.group(0)) if m else ""


def parse_heuristic(text: str, kind: str = "customer") -> dict[str, Any]:
    flat = str(text or "")
    items: list[dict[str, str]] = []
    if kind == "customer":
        hits: list[tuple[int, int, str]] = []
        for name, toks in known_products():
            for needle in [name, *toks]:
                pos = flat.find(needle)
                if pos >= 0:
                    hits.append((pos, len(needle), name))
                    break
        hits.sort()
        dedup: list[tuple[int, int, str]] = []
        for h in hits:
            if dedup and h[0] < dedup[-1][0] + dedup[-1][1]:
                continue  # overlapping mention (e.g. 全應援 inside 危疾全應援…)
            if any(h[2] == d[2] for d in dedup):
                continue
            dedup.append(h)
        for i, (pos, ln, name) in enumerate(dedup):
            end = dedup[i + 1][0] if i + 1 < len(dedup) else min(len(flat), pos + 600)
            offer = _squash(flat[pos + ln : end])[:400]
            if offer:
                items.append({"section": IMPORT_SECTION, "product": name, "offer": offer, "note": ""})
    else:
        for para in re.split(r"\n\s*\n", flat):
            p = _squash(para)
            if len(p) > 12 and re.search(r"\d+\s*%|\$\s?\d|HK\$|FYC", p, re.I):
                items.append({"section": IMPORT_SECTION, "product": p[:24], "offer": p[:400], "note": ""})
            if len(items) >= 20:
                break
    return {"banner": find_banner(flat), "footnote": "", "items": items, "method": "heuristic"}


_AI_SYSTEM = (
    "你係保險公司內部推廣資料整理員。由用戶貼上嘅 PDF 文字，抽出每個產品嘅優惠，"
    "只用 JSON 回覆，唔好加解釋。格式："
    '{"banner": "推廣期／適用條件一句", "footnote": "重要條款一句", '
    '"items": [{"section": "產品類別", "product": "產品名稱（用 PDF 原文）", '
    '"offer": "優惠重點（可多行，保留百分比／月數／金額）", "note": "限期或備註"}]}。'
    "冇提及嘅欄位留空字串。唔好作任何 PDF 冇寫嘅優惠。"
)


def _json_from_reply(raw: str) -> dict[str, Any]:
    s = str(raw or "").strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("AI 冇回傳 JSON")
    return json.loads(s[start : end + 1])


def parse_with_ai(text: str, kind: str = "customer") -> dict[str, Any]:
    from tt_core import coach_tim as ct

    label = "客戶優惠（每個產品一行）" if kind == "customer" else "營業員獎賞／佣金獎勵（每個獎賞一行）"
    messages = [{"role": "user", "content": f"類型：{label}\n\nPDF 文字：\n{text[:30000]}"}]
    if ct._secret_gemini_key():
        raw = ct.gemini_chat(messages, system=_AI_SYSTEM, api_key=ct._secret_gemini_key(), timeout=90)
    elif ct._secret_openai_key():
        raw = ct.openai_chat(messages, system=_AI_SYSTEM, api_key=ct._secret_openai_key(), timeout=90)
    else:
        raise RuntimeError("未設定 AI key")
    data = _json_from_reply(raw)
    items = []
    for it in data.get("items") or []:
        product = _squash(it.get("product"))
        offer = str(it.get("offer") or "").strip()
        if product and offer:
            items.append(
                {
                    "section": _squash(it.get("section")) or IMPORT_SECTION,
                    "product": product,
                    "offer": offer,
                    "note": _squash(it.get("note")),
                }
            )
    return {
        "banner": _squash(data.get("banner")),
        "footnote": _squash(data.get("footnote")),
        "items": items,
        "method": "ai",
    }


def parse(text: str, kind: str = "customer", *, use_ai: bool = True) -> dict[str, Any]:
    if use_ai:
        try:
            from tt_core.coach_tim import llm_configured

            if llm_configured():
                res = parse_with_ai(text, kind)
                if res["items"]:
                    return res
        except Exception as e:  # noqa: BLE001
            res = parse_heuristic(text, kind)
            res["ai_error"] = str(e)[:200]
            return res
    return parse_heuristic(text, kind)


# ── Merge + save ─────────────────────────────────────────────────────────────
def current_rows(quarter: str, kind: str) -> tuple[list[dict[str, str]], str, str]:
    """Rows currently shown for quarter/kind (sheet override, else built-in defaults)."""
    from tt_core.data import get_quarterly_catalog

    cat = get_quarterly_catalog(quarter, kind)
    rows: list[dict[str, str]] = []
    for sec in cat.get("sections") or []:
        cols = [str(c) for c in sec.get("columns") or []]
        for raw in sec.get("rows") or []:
            cells = [str(c) for c in raw] + [""] * max(0, len(cols) - len(raw))
            row = dict(zip(cols, cells))
            product = row.get("產品") or row.get("項目") or (cells[0] if cells else "")
            offer = row.get("優惠重點") or row.get("優惠") or row.get("詳情") or ""
            if not offer:
                offer = "\n".join(f"{c}：{v}" for c, v in list(row.items())[1:] if v and c != "備註")
            rows.append(
                {
                    "section": str(sec.get("title") or ""),
                    "product": product,
                    "offer": offer,
                    "note": row.get("備註", ""),
                }
            )
    banner = str(cat.get("banner") or "")
    if banner.startswith("以下為 Leader 自訂項目"):
        banner = ""
    return rows, banner, str(cat.get("footnote") or "")


def _same_product(a: str, b: str) -> bool:
    from tt_core.proposal_offers import PRODUCT_OFFER_TOKENS

    a, b = _squash(a), _squash(b)
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    for toks in PRODUCT_OFFER_TOKENS.values():
        if any(t in a for t in toks) and any(t in b for t in toks):
            return True
    return False


def merge(existing: list[dict[str, str]], parsed: list[dict[str, str]]) -> list[dict[str, str]]:
    """Update matching products in place; append new ones."""
    out = [dict(r) for r in existing]
    for p in parsed:
        for r in out:
            if _same_product(r["product"], p["product"]):
                r.update({"offer": p["offer"], "note": p.get("note") or r.get("note", "")})
                if p.get("section") and p["section"] != IMPORT_SECTION:
                    r["section"] = p["section"]
                break
        else:
            out.append(dict(p))
    return out


def save(
    quarter: str,
    kind: str,
    rows: list[dict[str, str]],
    *,
    banner: str = "",
    footnote: str = "",
) -> dict[str, Any]:
    """Replace this quarter/kind's sheet rows with ``rows``."""
    from tt_core.db import read_data, run_query_gs

    q, k = str(quarter).strip().upper(), str(kind).strip().lower()
    df = read_data("quarterly_offers")
    removed = 0
    if df is not None and not df.empty and {"quarter", "kind", "id"} <= set(df.columns):
        mask = (df["quarter"].astype(str).str.strip().str.upper() == q) & (
            df["kind"].astype(str).str.strip().str.lower() == k
        )
        for rid in df[mask]["id"].tolist():
            run_query_gs("DELETE", "quarterly_offers", row_id=rid)
            removed += 1
    now = str(datetime.datetime.now())
    to_write = []
    if banner or footnote:
        to_write.append({"title": OVERVIEW_TITLE, "detail": banner, "note": footnote, "section": ""})
    for r in rows:
        if _squash(r.get("product")) and str(r.get("offer") or "").strip():
            to_write.append(
                {
                    "title": _squash(r["product"]),
                    "detail": str(r["offer"]).strip(),
                    "note": _squash(r.get("note")),
                    "section": _squash(r.get("section")),
                }
            )
    synced = True
    for i, r in enumerate(to_write, start=1):
        ok = run_query_gs(
            "INSERT",
            "quarterly_offers",
            {"quarter": q, "kind": k, "sort": i, "updated_at": now, **r},
        )
        synced = synced and bool(ok)
    return {"written": len(to_write), "removed": removed, "synced": synced}
