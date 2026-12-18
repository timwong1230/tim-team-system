"""Polar Instagram calendar, DM replies, and Graph API dry-run."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_IG = _ROOT / "polar-ig"
if str(_IG) not in sys.path:
    sys.path.insert(0, str(_IG))

from polar_ig import brand
from polar_ig.content import HK, contains_cjk, pieces_between, pieces_on, preview
from polar_ig.inbox import reply_to
from polar_ig.publish import publish_piece


def test_bio_fits_and_is_english():
    assert brand.bio_ok()
    assert len(brand.BIO) <= 150
    assert not contains_cjk(brand.BIO)
    assert "Lockhart" in brand.BIO
    assert "6388 0878" in brand.BIO


def test_two_weeks_are_english_and_cover_locals_and_visitors():
    rows = preview(datetime(2026, 12, 1, tzinfo=HK).date(), 14)
    captions = "\n".join(row["caption"] for row in rows)
    assert not contains_cjk(captions)
    assert "Causeway Bay" in captions
    assert "Meditation" in captions
    assert "MTR" in captions
    kinds = {row["kind"] for row in rows}
    assert kinds == {"post", "story"}
    # Tue/Thu/Sat only for the feed. 1 Dec 2026 is a Tuesday.
    posts = [row for row in rows if row["kind"] == "post"]
    assert posts
    assert all(datetime.fromisoformat(row["scheduled_at"]).weekday() in {1, 3, 5} for row in posts)
    assert len([row for row in rows if row["kind"] == "story"]) == 28


def test_due_window_does_not_republish_yesterday():
    posted = datetime(2026, 12, 1, 14, 5, tzinfo=HK)
    soon = pieces_between(posted - timedelta(minutes=1), posted + timedelta(minutes=44))
    assert any(piece.id.endswith("story-open") for piece in soon)
    later = pieces_between(posted + timedelta(hours=2), posted + timedelta(hours=3))
    assert all(not piece.id.endswith("story-open") for piece in later)
    assert pieces_on(posted.date())


def test_dm_answers_facts_and_leaves_complaints():
    hours = reply_to("Are you open tonight?")
    assert hours["action"] == "reply"
    assert "2pm-2am" in hours["text"]
    where = reply_to("How do we get there from the MTR?")
    assert "Lockhart" in where["text"]
    book = reply_to("Can I book a table for 6?")
    assert "WhatsApp" in book["text"]
    complaint = reply_to("This bill is a scam, I want a refund")
    assert complaint["action"] == "escalate"
    assert complaint["text"] is None
    unknown = reply_to("Can you play my friend's song?")
    assert unknown["action"] == "escalate"


def test_publish_dry_run_does_not_call_instagram():
    piece = pieces_on(datetime(2026, 12, 1, tzinfo=HK).date())[0]
    called = []

    def transport(url, fields):
        called.append(url)
        return {"id": "should-not-run"}

    result = publish_piece(
        piece,
        image_url="https://example.com/polar.jpg",
        user_id="123",
        token="secret",
        dry_run=True,
        transport=transport,
    )
    assert result["dry_run"] is True
    assert called == []


def test_publish_uses_graph_container_then_publish():
    piece = [p for p in pieces_on(datetime(2026, 12, 1, tzinfo=HK).date()) if p.kind == "story"][0]
    seen = []

    def transport(url, fields):
        seen.append((url, fields.get("media_type"), fields.get("creation_id")))
        if url.endswith("/media"):
            return {"id": "container-1"}
        return {"id": "media-9"}

    result = publish_piece(
        piece,
        image_url="https://example.com/story.jpg",
        user_id="1789",
        token="token",
        dry_run=False,
        transport=transport,
    )
    assert result["media_id"] == "media-9"
    assert seen[0][0].endswith("/1789/media")
    assert seen[0][1] == "STORIES"
    assert seen[1][2] == "container-1"
