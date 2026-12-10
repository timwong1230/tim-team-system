"""AI Tim team knowledge base: Leader-uploaded PDFs, searched per question.

Documents are stored in the ``coach_knowledge`` sheet as one or more rows per
PDF (each row's ``text`` stays under the Sheets 50k-char cell limit). At
question time the text is cut into overlapping passages and ranked with a
small TF-IDF over CJK bigrams + Latin words, so no embedding API is needed.
"""

from __future__ import annotations

import datetime
import io
import math
import re
import threading
import uuid
from collections import Counter
from typing import Any

import pandas as pd

SHEET = "coach_knowledge"
PART_MAX_CHARS = 40_000
PASSAGE_CHARS = 900
PASSAGE_OVERLAP = 150
MAX_PDF_BYTES = 15 * 1024 * 1024

_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+")
_LATIN = re.compile(r"[a-z0-9][a-z0-9+.%$-]*[a-z0-9%]|[a-z0-9]{2,}")

_index_lock = threading.Lock()
_index: dict[str, Any] = {"key": None, "passages": [], "idf": {}}


# ── PDF → text ───────────────────────────────────────────────────────────────
def extract_pdf_text(pdf_bytes: bytes) -> tuple[str, int]:
    """Return (text, page_count). Falls back to PyMuPDF when pypdf finds no text."""
    text, pages = "", 0
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = len(reader.pages)
        text = "\n\n".join((p.extract_text() or "") for p in reader.pages)
    except Exception:
        text = ""
    if len(text.strip()) < 50:
        try:
            import fitz  # PyMuPDF

            with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
                pages = doc.page_count
                text = "\n\n".join(page.get_text() for page in doc)
        except Exception:
            pass
    return clean_text(text), pages


def clean_text(text: str) -> str:
    text = str(text or "").replace("\x00", "")
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_parts(text: str, max_chars: int = PART_MAX_CHARS) -> list[str]:
    parts, buf = [], ""
    for para in text.split("\n\n"):
        while len(para) > max_chars:
            if buf:
                parts.append(buf)
                buf = ""
            parts.append(para[:max_chars])
            para = para[max_chars:]
        if len(buf) + len(para) + 2 > max_chars and buf:
            parts.append(buf)
            buf = para
        else:
            buf = f"{buf}\n\n{para}" if buf else para
    if buf.strip():
        parts.append(buf)
    return parts


# ── Storage ──────────────────────────────────────────────────────────────────
def _rows() -> pd.DataFrame:
    from tt_core.db import read_data

    df = read_data(SHEET)
    if df is None or df.empty or "doc_id" not in df.columns:
        return pd.DataFrame(columns=["id", "doc_id", "title", "part", "text", "pages", "uploaded_by", "uploaded_at"])
    return df


def add_document(title: str, pdf_bytes: bytes, *, uploaded_by: str = "") -> dict[str, Any]:
    from tt_core.db import run_query_gs

    if len(pdf_bytes) > MAX_PDF_BYTES:
        return {"ok": False, "message": "PDF 太大（上限 15MB）"}
    text, pages = extract_pdf_text(pdf_bytes)
    if len(text) < 50:
        return {"ok": False, "message": "讀唔到 PDF 入面嘅文字（可能係掃描圖片）。請用有文字層嘅 PDF。"}
    title = str(title or "").strip() or "未命名資料"
    doc_id = uuid.uuid4().hex[:10]
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    parts = split_parts(text)
    synced = True
    for i, part in enumerate(parts, start=1):
        ok = run_query_gs(
            "INSERT",
            SHEET,
            {
                "doc_id": doc_id,
                "title": title,
                "part": i,
                "text": part,
                "pages": pages,
                "uploaded_by": uploaded_by,
                "uploaded_at": now,
            },
        )
        synced = synced and bool(ok)
    invalidate_index()
    return {
        "ok": True,
        "doc_id": doc_id,
        "pages": pages,
        "chars": len(text),
        "parts": len(parts),
        "synced": synced,
        "message": f"已加入「{title}」：{pages} 頁、約 {len(text):,} 字",
    }


def list_documents() -> list[dict[str, Any]]:
    df = _rows()
    if df.empty:
        return []
    out = []
    for doc_id, g in df.groupby("doc_id", sort=False):
        if not str(doc_id).strip():
            continue
        first = g.iloc[0]
        out.append(
            {
                "doc_id": str(doc_id),
                "title": str(first.get("title") or ""),
                "pages": str(first.get("pages") or ""),
                "chars": int(g["text"].astype(str).str.len().sum()),
                "uploaded_by": str(first.get("uploaded_by") or ""),
                "uploaded_at": str(first.get("uploaded_at") or ""),
            }
        )
    out.sort(key=lambda d: d["uploaded_at"], reverse=True)
    return out


def delete_document(doc_id: str) -> int:
    from tt_core.db import run_query_gs

    df = _rows()
    if df.empty:
        return 0
    ids = df[df["doc_id"].astype(str) == str(doc_id)]["id"].tolist()
    for rid in ids:
        run_query_gs("DELETE", SHEET, row_id=rid)
    invalidate_index()
    return len(ids)


# ── Retrieval ────────────────────────────────────────────────────────────────
def tokens(text: str) -> list[str]:
    low = str(text or "").lower()
    out = _LATIN.findall(low)
    for run in _CJK.findall(low):
        if len(run) == 1:
            out.append(run)
        else:
            out.extend(run[i : i + 2] for i in range(len(run) - 1))
    return out


def _passages(text: str) -> list[str]:
    text = str(text or "")
    if len(text) <= PASSAGE_CHARS:
        return [text] if text.strip() else []
    step = PASSAGE_CHARS - PASSAGE_OVERLAP
    return [text[i : i + PASSAGE_CHARS] for i in range(0, len(text) - PASSAGE_OVERLAP, step)]


def invalidate_index() -> None:
    with _index_lock:
        _index["key"] = None


def _build_index(df: pd.DataFrame) -> None:
    key = (len(df), tuple(df["id"].astype(str).tolist()) if "id" in df.columns else ())
    with _index_lock:
        if _index["key"] == key:
            return
    passages = []
    df_counts: Counter = Counter()
    for _, r in df.iterrows():
        for p in _passages(r.get("text")):
            toks = Counter(tokens(p))
            if not toks:
                continue
            passages.append({"title": str(r.get("title") or ""), "text": p, "tf": toks})
            df_counts.update(toks.keys())
    n = max(len(passages), 1)
    idf = {t: math.log(1 + n / c) for t, c in df_counts.items()}
    with _index_lock:
        _index.update({"key": key, "passages": passages, "idf": idf})


def search(query: str, k: int = 3, *, df: pd.DataFrame | None = None) -> list[dict[str, Any]]:
    q = set(tokens(query))
    if not q:
        return []
    try:
        data = _rows() if df is None else df
    except Exception:
        return []
    if data is None or data.empty:
        return []
    _build_index(data)
    with _index_lock:
        passages, idf = list(_index["passages"]), dict(_index["idf"])
    # Need at least two distinct query terms in a passage so small talk
    # ("早晨") doesn't drag in random material.
    need = min(2, len(q))
    scored = []
    for p in passages:
        hit = [t for t in q if t in p["tf"]]
        if len(hit) < need:
            continue
        s = sum((1 + math.log(p["tf"][t])) * idf.get(t, 0) for t in hit)
        scored.append((s, p))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [{"title": p["title"], "text": p["text"].strip(), "score": round(s, 2)} for s, p in scored[:k]]


def format_for_prompt(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return ""
    lines = ["\n團隊知識庫摘錄（Leader 上載嘅資料；答產品／條款／流程問題時優先引用，並講明出處標題；摘錄冇講嘅唔好作）："]
    for i, h in enumerate(hits, start=1):
        lines.append(f"[{i}]《{h['title']}》\n{h['text']}")
    return "\n".join(lines) + "\n"
