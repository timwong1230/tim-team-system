"""Client book API — synthetic CSV and disposable schema only."""

import base64
import os
from pathlib import Path
from uuid import uuid4

import pytest

DSN = os.getenv("M2_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable M2_TEST_DATABASE_URL")
SAMPLE = Path(__file__).resolve().parents[2] / "templates" / "fwd_client_list_sample.csv"


@pytest.fixture
def workspace(monkeypatch):
    import psycopg
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row
    from m2_api import client_book

    schema = "book_" + uuid4().hex

    def connect():
        return psycopg.connect(DSN, options=f"-csearch_path={schema}", row_factory=dict_row)

    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            with connect() as db:
                root = Path(__file__).parents[1]
                for name in ("schema.sql", "client_book.sql"):
                    db.execute((root / name).read_text(encoding="utf-8"))
                db.execute("""INSERT INTO m2_users(username,password_hash,role,active) VALUES
                              ('Tim','pbkdf2_sha256$test','Member',true),
                              ('Guest','pbkdf2_sha256$test','Guest',true)""")
            monkeypatch.setattr(client_book, "connection", connect)
            app = FastAPI()
            app.include_router(client_book.router, prefix="/api")
            user = {"username": "Tim", "role": "Member"}
            app.dependency_overrides[client_book.current_user] = lambda: user
            with TestClient(app) as client:
                yield client, connect, user
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def test_guest_blocked(workspace, monkeypatch):
    from m2_api import client_book
    client, connect, user = workspace
    user["username"] = "Guest"
    user["role"] = "Guest"
    assert client.get("/api/book").status_code == 403


def test_import_detail_and_pdf(workspace):
    client, connect, user = workspace
    raw = SAMPLE.read_bytes()
    preview = client.post("/api/book/preview", json={
        "filename": "sample.csv",
        "content": base64.b64encode(raw).decode(),
    })
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["person_count"] == 3 and body["policy_count"] == 3
    confirm = client.post("/api/book/confirm", json={"token": body["token"], "confirm": True})
    assert confirm.status_code == 200, confirm.text
    overview = client.get("/api/book")
    assert overview.status_code == 200
    data = overview.json()
    assert data["summary"]["person_count"] == 3
    key = data["people"][0]["person_key"]
    detail = client.get(f"/api/book/people/{key}")
    assert detail.status_code == 200
    assert detail.json()["pillars"]
    pdf = client.post(f"/api/book/people/{key}/lifesaver.pdf", json={})
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM m2_book_people").fetchone()["n"] == 3
        assert db.execute("SELECT count(*) AS n FROM m2_book_covers").fetchone()["n"] == 4
