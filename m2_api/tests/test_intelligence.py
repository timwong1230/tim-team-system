"""Authenticated router rehearsal in an isolated schema; no live AI, RSS or Sheets."""
import base64
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

DSN = os.getenv("M2_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Requires M2_TEST_DATABASE_URL")
LIBRARY = "/api/coach/knowledge"
PRACTICE = "/api/coach/practice"


@pytest.fixture
def workspace(monkeypatch):
    import psycopg
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    from m2_api import intelligence as module

    def unavailable(*args, **kwargs):
        pytest.fail("Unexpected external call")

    monkeypatch.setattr(module, "HTTPSConnection", unavailable)
    monkeypatch.setattr(module.daily_news, "urlopen", unavailable)
    monkeypatch.setattr(module.coach_knowledge, "_rows", unavailable)
    for name in ("M2_STAGING_DATABASE_URL", "M2_GEMINI_API_KEY", "M2_GEMINI_MODEL", "M2_NEWS_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    schema = "test_intelligence_" + uuid4().hex

    def connect():
        return psycopg.connect(DSN, options=f"-csearch_path={schema}", row_factory=dict_row)

    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            with connect() as db:
                for name in ("schema.sql", "intelligence.sql", "intelligence.sql"):
                    db.execute((Path(__file__).parents[1] / name).read_text())
                db.execute("""INSERT INTO m2_users (username, password_hash, role)
                              VALUES ('Amy', 'pbkdf2_sha256$test', 'Member'),
                                     ('Tim', 'pbkdf2_sha256$test', 'Leader')""")
            monkeypatch.setattr(module, "connection", connect)
            app = FastAPI()
            app.include_router(module.router, prefix="/api")
            user = {"username": "Amy", "role": "Member"}
            with TestClient(app) as client:
                assert client.get(LIBRARY).status_code == client.get("/api/news").status_code == 401
                assert client.post(PRACTICE, json={"topic": "meeting"}).status_code == 401
                app.dependency_overrides[module.current_user] = lambda: user
                yield client, user, module
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def test_knowledge_roles_retrieval_and_removal(workspace):
    from fpdf import FPDF

    client, user, _ = workspace
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(160, 8, "Training handbook: check retirement planning goals before recommending options.")
    body = {"title": "培訓手冊", "pdf": base64.b64encode(pdf.output()).decode()}
    query = {"question": "retirement planning"}
    assert client.post(LIBRARY, json=body).status_code == 403
    assert client.post(LIBRARY + "/search", json=query).json()["hits"] == []
    user.update(username="Tim", role="Leader")
    for invalid in ({"pdf": "!"}, {"pdf": "YWJj"}, {"title": "  "}):
        assert client.post(LIBRARY, json=body | invalid).status_code == 422
    created = client.post(LIBRARY, json=body).json()
    assert not created["duplicate"]
    assert client.post(LIBRARY, json=body).json() == created | {"duplicate": True}
    path = LIBRARY + "/" + created["id"]
    user.update(username="Amy", role="Member")
    [doc] = client.get(LIBRARY).json()["documents"]
    assert set(doc) == {"id", "title", "pages", "chars"}
    assert doc["pages"] == 1 and doc["title"] == body["title"]
    [hit] = client.post(LIBRARY + "/search", json=query).json()["hits"]
    assert hit["title"] == body["title"] and "retirement planning" in hit["text"]
    assert client.delete(path).status_code == 403
    user.update(username="Tim", role="Leader")
    assert client.delete(path).status_code == 200
    assert not client.post(LIBRARY + "/search", json=query).json()["hits"]


def test_external_requires_configuration_and_never_runs_on_staging(workspace, monkeypatch):
    client, _, _ = workspace
    for staging in (False, True):
        if staging:
            monkeypatch.setenv("M2_STAGING_DATABASE_URL", "staging")
            monkeypatch.setenv("M2_GEMINI_API_KEY", "fake")
            monkeypatch.setenv("M2_NEWS_ENABLED", "1")
        assert not client.get(LIBRARY).json()["gemini"]
        assert client.post(PRACTICE, json={"topic": "meeting", "consent": True}).json()["source"] == "local"
        news = client.get("/api/news").json()
        assert news["sample"] and len(news["items"]) == 5
        assert len({i["pillar"] for i in news["items"]}) == 3
        assert all("示例" in i["wa_text"] and not i["url"] for i in news["items"])


def test_consent_fixed_prompts_only_and_provider_fallback(workspace, monkeypatch):
    client, _, module = workspace
    monkeypatch.setenv("M2_GEMINI_API_KEY", "test-only")
    library = client.get(LIBRARY).json()
    assert library["gemini"] and "test-only" not in str(library)
    topic = library["topics"][0]
    request = {"topic": topic["id"]}
    local = client.post(PRACTICE, json=request).json()
    assert local["source"] == "local"
    assert client.post(PRACTICE, json=request | {"consent": "true"}).status_code == 422
    request["consent"] = True
    assert client.post(PRACTICE, json=request | {"question": "私人資料"}).status_code == 422
    assert client.post(PRACTICE, json=request | {"topic": "私人資料"}).status_code == 422
    sent = []

    class Provider:
        def __init__(self, host, timeout):
            self.status = 200

        def request(self, method, path, body, headers):
            sent.append((method, path, json.loads(body), headers))

        def getresponse(self):
            return self

        def read(self, limit):
            return b'{"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"sample"}]}}]}'

        def close(self):
            pass

    monkeypatch.setattr(module, "HTTPSConnection", Provider)
    assert client.post(PRACTICE, json=request).json() == {"answer": "sample", "source": "Gemini"}
    [(method, path, data, headers)] = sent
    assert method == "POST" and "test-only" not in path and headers["x-goog-api-key"] == "test-only"
    assert "Amy" not in str(data)
    assert data["contents"] == [{"role": "user", "parts": [{"text": topic["question"]}]}]

    def timeout(*args, **kwargs):
        raise TimeoutError("untrusted provider details")

    monkeypatch.setattr(module, "HTTPSConnection", timeout)
    assert client.post(PRACTICE, json=request).json() == local


def test_news_prioritises_and_pins_only_successes(workspace, monkeypatch):
    client, _, module = workspace
    monkeypatch.setenv("M2_NEWS_ENABLED", "1")
    monkeypatch.setattr(module.daily_news, "_FEEDS", [("finance", "示範來源", "fake")])
    rows = []
    monkeypatch.setattr(module.daily_news, "_fetch_feed_safe", lambda *args: (rows, None))
    assert not client.get("/api/news").json()["items"]
    article = {"title": "香港利率走勢", "pillar": "finance", "source": "示範來源", "url": "https://example.org"}
    rows.extend([article, article, article | {"title": "忽略", "url": "javascript:void(0)"}])
    news = client.get("/api/news").json()
    assert not news["sample"]
    [item] = news["items"]
    assert item["pillar_label"] == "金融經濟" and article["title"] in item["wa_text"]
    rows.clear()
    assert client.get("/api/news").json() == news
