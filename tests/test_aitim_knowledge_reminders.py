"""AI Tim knowledge base retrieval + Telegram reminder messages."""

from __future__ import annotations

import datetime
import io
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tt_core import coach_knowledge as kb  # noqa: E402
from tt_core import telegram_reminders as tr  # noqa: E402


def _kb_df():
    return pd.DataFrame(
        [
            {
                "id": "1",
                "doc_id": "a",
                "title": "危疾全應援小冊子",
                "part": "1",
                "text": "危疾全應援 提供多次賠償。癌症、心臟病、中風均可多次索償，最高賠償 900% 保額。等候期 90 日。",
            },
            {
                "id": "2",
                "doc_id": "b",
                "title": "異議處理 Script",
                "part": "1",
                "text": "客戶話「我考慮下」：先認同，再問佢最擔心嘅係保費定係保障範圍，約下一次見面。",
            },
        ]
    )


def test_tokens_mix_cjk_bigrams_and_latin():
    t = kb.tokens("MDRT 危疾保障")
    assert "mdrt" in t and "危疾" in t and "疾保" in t


def test_search_ranks_relevant_doc_first():
    kb.invalidate_index()
    hits = kb.search("危疾可以賠幾多次？", df=_kb_df())
    assert hits and hits[0]["title"] == "危疾全應援小冊子"
    hits = kb.search("客戶話考慮下點回應", df=_kb_df())
    assert hits and hits[0]["title"] == "異議處理 Script"


def test_search_ignores_small_talk():
    kb.invalidate_index()
    assert kb.search("早晨", df=_kb_df()) == []
    assert kb.search("", df=_kb_df()) == []


def test_split_parts_respects_cell_limit():
    text = "\n\n".join(["字" * 900] * 100)
    parts = kb.split_parts(text, max_chars=40_000)
    assert len(parts) >= 3
    assert all(len(p) <= 40_000 for p in parts)
    assert sum(len(p) for p in parts) >= 90_000


def test_extract_pdf_text_roundtrip():
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Critical illness multiple claims up to 900 percent sum assured.")
    buf = io.BytesIO(doc.tobytes())
    text, pages = kb.extract_pdf_text(buf.getvalue())
    assert pages == 1 and "900 percent" in text


def test_add_document_rejects_imageless_pdf(monkeypatch):
    monkeypatch.setattr(kb, "extract_pdf_text", lambda b: ("", 3))
    res = kb.add_document("x", b"%PDF-1.4")
    assert res["ok"] is False and "文字" in res["message"]


def test_add_document_stores_parts(monkeypatch):
    calls = []
    import tt_core.db as db

    monkeypatch.setattr(kb, "extract_pdf_text", lambda b: ("內容" * 100, 2))
    monkeypatch.setattr(db, "run_query_gs", lambda *a, **k: calls.append(a) or True)
    res = kb.add_document("產品", b"%PDF")
    assert res["ok"] and res["parts"] == 1 and res["synced"]
    assert calls[0][0] == "INSERT" and calls[0][1] == "coach_knowledge"
    assert calls[0][2]["title"] == "產品" and calls[0][2]["pages"] == 2


def test_prompt_includes_knowledge():
    from tt_core.coach_tim import offline_reply, system_prompt

    ctx = {"username": "Tim", "knowledge": [{"title": "小冊子", "text": "最高賠償 900%", "score": 3}]}
    assert "團隊知識庫摘錄" in system_prompt(ctx) and "《小冊子》" in system_prompt(ctx)
    assert "📚 知識庫《小冊子》" in offline_reply("危疾賠幾多", ctx)


def test_daily_message_only_counts_due_and_overdue():
    today = datetime.date(2026, 12, 10)
    due = pd.DataFrame(
        [
            {"person": "Ave", "next_action": "約 Fact find", "next_date": pd.Timestamp("2026-12-08")},
            {"person": "Ben", "next_action": "", "next_date": pd.Timestamp("2026-12-10")},
        ]
    )
    msg = tr.daily_message("Tim", due, today)
    assert "今日要跟 2 個" in msg
    assert "1 個已逾期" in msg and "M+2" in msg
    assert all(value not in msg for value in ("Ave", "Ben", "約 Fact find", "2026-12-08"))
    assert tr.daily_message("Tim", due.iloc[0:0], today) is None


def test_weekly_message_only_when_short():
    assert tr.weekly_message("KK", 3, 3) is None
    msg = tr.weekly_message("KK", 1, 3)
    assert "得 1 個活動" in msg and "仲差 2 個" in msg


def test_find_start_chat_matches_code():
    updates = [
        {"message": {"text": "/start other", "chat": {"id": 1}}},
        {"message": {"text": "/start abcd1234", "chat": {"id": 42}}},
        {"message": {"text": "hello", "chat": {"id": 7}}},
    ]
    assert tr.find_start_chat(updates, "abcd1234") == "42"
    assert tr.find_start_chat(updates, "zzz") == ""


def test_run_sends_only_needed(monkeypatch):
    import tt_core.data as data

    monkeypatch.setattr(tr, "linked_chats", lambda: {"Tim": "1", "KK": "2"})
    weekly = pd.DataFrame([{"username": "Tim", "wk_count": 4}, {"username": "KK", "wk_count": 1}])
    monkeypatch.setattr(data, "get_weekly_data", lambda: (weekly, None, None))
    sent = []
    monkeypatch.setattr(tr, "send", lambda chat, text, token=None: sent.append((chat, text)))
    res = tr.run("weekly")
    assert [s[0] for s in sent] == ["2"]
    assert res["skipped"] == ["Tim"]


def test_script_skips_without_secrets():
    env = {k: v for k, v in os.environ.items() if k not in ("GSPREAD_KEY", "TELEGRAM_BOT_TOKEN")}
    out = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "send_telegram_reminders.py"), "daily"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert out.returncode == 0 and "skipping" in out.stdout
