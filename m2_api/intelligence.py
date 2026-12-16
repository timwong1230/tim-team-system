"""AI Tim and HK daily briefings, independent of Sheets and Streamlit settings."""

import base64
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPSConnection
from threading import Lock
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from tt_core import coach_knowledge, coach_tim, daily_news

from .auth import current_user
from .db import connection

router = APIRouter()
MAX_BYTES = 5 * 1024 * 1024
MAX_CHARS = 250_000
_search_lock = Lock()
_news_lock = Lock()

# Only these public, server-owned questions may cross the AI boundary. Never
# interpolate the viewer, the local conversation, metrics, or PDF snippets.
PRACTICE = {
    "meeting": (
        "第一次見面，點樣了解對方嘅保障需要？",
        "先問：「你最想保障邊個？如果收入停咗半年，邊筆開支最擔心？」聽完用自己嘅說話覆述一次，確認理解先再傾方案。",
    ),
    "followup": (
        "對方話想諗吓，點樣跟進先唔會畀壓力？",
        "可以話：「明白，慢慢諗。係預算、保障範圍，定有啲地方想再了解？我可以整理一頁重點。下星期先再傾，好唔好？」",
    ),
    "recruit": (
        "點樣同有興趣入行嘅朋友傾第一步？",
        "問吓佢對工作時間、收入同培訓有咩期望。分享真實工作日程同入行要求，講清楚收入唔保證，再邀請佢旁聽一次分享。",
    ),
}


def _gemini_key():
    if os.getenv("M2_STAGING_DATABASE_URL"):
        return ""
    return os.getenv("M2_GEMINI_API_KEY", "").strip()


def _generate(question, key):
    # One request only: the legacy chat client retries multiple models for
    # longer than the workspace deadline, and may put keys in the URL.
    model = os.getenv("M2_GEMINI_MODEL", coach_tim.DEFAULT_GEMINI_MODEL)
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
        return ""
    payload = {
        "systemInstruction": {"parts": [{"text": (
            "你係 AI Tim，用繁體廣東話提供三句簡短對話示範，純粹練習溝通。"
            "唔好假設有客戶資料，唔好推介產品、承諾回報或作出核保判斷。"
        )}]},
        "contents": coach_tim._gemini_contents([{"role": "user", "content": question}]),
        "generationConfig": {"maxOutputTokens": 1024},
    }
    client = HTTPSConnection("generativelanguage.googleapis.com", timeout=8)
    try:
        client.request("POST", f"/v1beta/models/{model}:generateContent", json.dumps(payload),
                       {"Content-Type": "application/json", "x-goog-api-key": key})
        response = client.getresponse()
        if response.status != 200:
            return ""
        candidate = json.loads(response.read(128_000))["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            return ""
        return "".join(p.get("text", "") for p in candidate["content"]["parts"]
                       if not p.get("thought")).strip()
    finally:
        client.close()


class Practice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str
    consent: StrictBool = False


@router.post("/coach/practice")
def practice(body: Practice, user=Depends(current_user)):
    if body.topic not in PRACTICE:
        raise HTTPException(422, "請選擇一條練習題。")
    question, fallback = PRACTICE[body.topic]
    key = _gemini_key()
    if body.consent and key:
        try:
            answer = _generate(question, key)
        except Exception:
            # Provider errors may include confidential request information.
            answer = ""
        if answer:
            return {"answer": answer, "source": "Gemini"}
    return {"answer": fallback, "source": "local"}


def leader(user=Depends(current_user)):
    if user["role"] != "Leader":
        raise HTTPException(403, "只有 Leader 可以管理團隊知識庫。")
    return user


@router.get("/coach/knowledge")
def knowledge(user=Depends(current_user)):
    with connection() as db:
        documents = db.execute("""
            SELECT id, title, pages, length(body) AS chars FROM m2_coach_documents
            ORDER BY uploaded_at DESC, id
        """).fetchall()
    return {"documents": documents, "gemini": bool(_gemini_key()),
            "topics": [{"id": k, "question": v[0]} for k, v in PRACTICE.items()]}


class Document(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    pdf: str = Field(max_length=4 * ((MAX_BYTES + 2) // 3))


@router.post("/coach/knowledge")
def add_document(body: Document, user=Depends(leader)):
    title = body.title.strip()
    if not title or "\0" in title:
        raise HTTPException(422, "請填寫文件標題。")
    try:
        pdf = base64.b64decode(body.pdf, validate=True)
    except ValueError:
        raise HTTPException(422, "讀唔到 PDF，請重新選擇。") from None
    if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_BYTES:
        raise HTTPException(422, "請選擇 5 MB 以內嘅 PDF。")
    text, pages = coach_knowledge.extract_pdf_text(pdf)
    if not pages or len(text) < 50:
        raise HTTPException(422, "讀唔到足夠文字，請用至少有 50 字、無密碼嘅文字版 PDF。")
    if len(text) > MAX_CHARS:
        raise HTTPException(422, "每份文件最多 25 萬字，請分拆再上載。")
    digest = hashlib.sha256(text.encode()).hexdigest()
    with connection() as db:
        # Bound the footprint of the shared in-memory passage index.
        db.execute("LOCK TABLE m2_coach_documents IN SHARE ROW EXCLUSIVE MODE")
        existing = db.execute("SELECT id FROM m2_coach_documents WHERE digest=%s", (digest,)).fetchone()
        if existing:
            return {"id": existing["id"], "duplicate": True}
        used = db.execute("SELECT coalesce(sum(length(body)),0) AS n FROM m2_coach_documents").fetchone()
        if used["n"] + len(text) > 1_000_000:
            raise HTTPException(409, "知識庫上限係 100 萬字，請先移除舊文件。")
        doc_id = uuid4()
        db.execute("""
            INSERT INTO m2_coach_documents (id, digest, title, pages, body, uploaded_by)
            VALUES (%s,%s,%s,%s,%s,%s)
        """, (doc_id, digest, title, pages, text, user["username"]))
    return {"id": doc_id, "duplicate": False}


@router.delete("/coach/knowledge/{doc_id}")
def remove_document(doc_id: UUID, user=Depends(leader)):
    with connection() as db:
        db.execute("DELETE FROM m2_coach_documents WHERE id=%s", (doc_id,))
    return {"id": doc_id}


class Search(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@router.post("/coach/knowledge/search")
def search(body: Search, user=Depends(current_user)):
    # Core search caches one index by ordered row IDs. Pass an explicit frame
    # (including when empty) and keep concurrent rebuilds and lookups together.
    with _search_lock:
        with connection() as db:
            rows = db.execute("SELECT id, title, body AS text FROM m2_coach_documents ORDER BY id").fetchall()
        hits = coach_knowledge.search(body.question, k=2, df=pd.DataFrame(rows))
    return {"hits": [{"title": h["title"], "text": h["text"]} for h in hits]}


SAMPLES = [
    ("society", "人口老化下，家庭點樣分擔長者照顧開支？"),
    ("society", "醫療費用上升，家庭應急錢夠用幾耐？"),
    ("finance", "樓按利率有變，供樓家庭點樣預留緩衝？"),
    ("finance", "通脹影響日常開支，退休預算要點調整？"),
    ("china", "大灣區跨境生活普及，兩地醫療安排有咩要留意？"),
]


def _article_url(url):
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and bool(parts.hostname) and not parts.username
    except ValueError:
        return False


def _headlines(day):
    # Reuse only the feed and ranking helpers: fetch_daily_headlines also
    # reads/writes legacy settings. Pin successful picks in PostgreSQL instead.
    with _news_lock:
        with connection() as db:
            cached = db.execute("SELECT items FROM m2_news WHERE day=%s", (day,)).fetchone()
        if cached:
            return cached["items"]
        with ThreadPoolExecutor(max_workers=7) as pool:
            feeds = [pool.submit(daily_news._fetch_feed_safe, *feed) for feed in daily_news._FEEDS]
            rows = [row for feed in feeds for row in feed.result()[0] if _article_url(row["url"])]
        items = daily_news._pick_priority(rows)
        if items:
            with connection() as db:
                db.execute("INSERT INTO m2_news(day,items) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                           (day, Jsonb(items)))
                return db.execute("SELECT items FROM m2_news WHERE day=%s", (day,)).fetchone()["items"]
        return []


@router.get("/news")
def news(user=Depends(current_user)):
    day = daily_news._hk_today()
    if os.getenv("M2_STAGING_DATABASE_URL") or os.getenv("M2_NEWS_ENABLED") != "1":
        items = [{"pillar": pillar, "pillar_label": daily_news.PILLAR_LABELS[pillar],
                  "title": title, "source": "示例", "url": None,
                  "wa_text": "【示例・非真實新聞】\n" + daily_news.whatsapp_opener(title, pillar)}
                 for pillar, title in SAMPLES]
        return {"day": day, "sample": True, "items": items}
    return {"day": day, "sample": False, "items": _headlines(day)}
