"""Local reference tools and disposable PostgreSQL catalogues; no live services."""

import base64
import os
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

ROOT = "/api/resources"
DSN = os.getenv("M2_TEST_DATABASE_URL")


@pytest.fixture
def client(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("psycopg")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from m2_api import resources as r

    monkeypatch.setenv("M2_STAGING_DATABASE_URL", "isolated")
    monkeypatch.setattr(r.drive, "service", lambda: pytest.fail("unexpected Drive access"))
    monkeypatch.setattr(r.client_pdf, "urlopen", lambda *_a, **_kw: pytest.fail("remote font"))
    app = FastAPI()
    app.include_router(r.router, prefix="/api")
    user = {"username": "陳顧問", "role": "Leader", "must_change": False}
    app.dependency_overrides[r.current_user] = lambda: user
    with TestClient(app) as c:
        yield c, user


@pytest.fixture
def catalog(client, monkeypatch):
    if not DSN:
        pytest.skip("Requires disposable M2_TEST_DATABASE_URL")
    import psycopg
    from psycopg.rows import dict_row
    from m2_api import resources as r

    schema = "resources_" + uuid4().hex

    def connect():
        return psycopg.connect(DSN, options=f"-csearch_path={schema}", row_factory=dict_row)

    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            sql = Path(r.__file__).with_suffix(".sql").read_text()
            with connect() as db:
                db.execute(sql)
                db.execute(sql)
            monkeypatch.setattr(r, "connection", connect)
            yield client
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def test_authorization(client):
    c, user = client
    user["role"] = "Member"
    for path in ("forms", "forms/remove", "forms/folder", "forms/sync", "offers", "offers/preview"):
        assert c.post(f"{ROOT}/{path}", json={}).status_code == 403
    c.app.dependency_overrides.clear()
    for page in ("underwriting", "recruit", "offers", "forms"):
        assert c.get(f"{ROOT}/{page}").status_code == 401
    for path in ("report", "forms/download", "offers/leaflet", "underwriting", "recruit"):
        assert c.post(f"{ROOT}/{path}", json={}).status_code == 401


def test_offers_preserve_conditions_and_isolate_quarter_kind(catalog):
    from m2_api import resources as r

    c, user = catalog
    url = ROOT + "/offers"
    stock = c.get(url + "?quarter=Q4").json()
    assert not stock["custom"] and "PDM76" in stock["banner"]
    assert any("躉繳 <$200k" in row["offer"] for row in stock["rows"])
    q1 = c.get(url + "?quarter=Q1").json()
    assert not q1["custom"] and "PDM98" in q1["banner"]
    assert any("盈·一生" in row["product"] for row in q1["rows"])
    assert c.post(url + "/leaflet").content.startswith(b"%PDF")
    key = dict(quarter="Q4", kind="customer", version=stock["version"])
    edit = dict(**key, rows=[dict(product="醫家保", offer="首年 2 個月", section="醫療")],
                banner="新推廣期", footnote="限期")
    assert c.post(url, json=edit).json() == {"written": 1}
    assert c.post(url, json=edit).status_code == 409
    assert c.get(url + "?quarter=Q4&kind=agent").json()["custom"] is False
    assert c.get(url + "?quarter=Q3").json()["sections"] == []
    assert c.get(url + "?quarter=Q5").status_code == 422
    custom = c.get(url + "?quarter=Q4").json()
    assert custom["rows"][0]["offer"] == "首年 2 個月" and custom["footnote"] == "限期"
    assert r.get_quarterly_catalog("Q4", "customer")["banner"] == "新推廣期"
    key.update(version=custom["version"])
    assert c.post(url, json=dict(**key, rows=[])).status_code == 422
    assert c.post(url, json=dict(**key, rows=[], reset=True)).status_code == 200
    user["role"] = "Member"
    member = c.get(url + "?quarter=Q4").json()
    assert member["sections"] == stock["sections"] and "rows" not in member


def test_pdf_preview_is_offline_review_only(catalog, monkeypatch):
    from fpdf import FPDF
    from m2_api import resources as r

    c, _ = catalog
    url = ROOT + "/offers"
    monkeypatch.setattr(r.offer_import, "parse_with_ai", lambda *_: pytest.fail("external AI"))
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text="Agent quarterly reward: 20% of FYC on eligible annual policies, test only.")
    stock = c.get(url + "?quarter=Q4&kind=agent").json()
    body = dict(data=base64.b64encode(pdf.output()).decode(), mode="merge",
                quarter="Q4", kind="agent", version=stock["version"])
    result = c.post(url + "/preview", json=body).json()
    assert result["pages"] == result["parsed"] == 1
    assert len(result["rows"]) == len(stock["rows"]) + 1
    result = c.post(url + "/preview", json={**body, "mode": "replace"}).json()
    assert len(result["rows"]) == 1 and "20%" in result["rows"][0]["offer"]
    assert c.get(url + "?quarter=Q4&kind=agent").json() == stock
    assert c.post(url + "/preview", json={**body, "data": "bm90UERG"}).status_code == 422


def test_staging_examples_local_upload_download_remove(catalog):
    c, user = catalog
    url = ROOT + "/forms"
    fields = dict(category="培訓工具", note="12 月")
    assert c.post(url + "/folder", json={"folder": "test"}).status_code == 403
    assert c.post(url + "/sync", json=fields).status_code == 403
    before = c.get(url).json()
    assert before["staging"] and len(before["forms"]) >= 2
    sample = before["forms"][0]
    assert "測試範例" in c.post(url + "/download", json={"id": sample["id"]}).text
    body = dict(**fields, filename="講義.txt", data="YWJj")
    assert c.post(url, json={**body, "filename": "wrong.html"}).status_code == 422
    assert c.post(url, json={**body, "data": "***"}).status_code == 422
    assert c.post(url, json=body).status_code == 200
    user["role"] = "Member"
    row = c.get(url).json()["forms"][0]
    assert row["title"] == "講義" and row["uploaded_by"] == user["username"]
    assert "content" not in row and "drive_file_id" not in row
    ref = {"id": row["id"]}
    assert c.post(url + "/download", json=ref).content == b"abc"
    assert c.post(url + "/remove", json=ref).status_code == 403
    user["role"] = "Leader"
    assert c.post(url + "/remove", json=ref).status_code == 200
    assert c.post(url + "/download", json=ref).status_code == 404


def test_drive_readonly_paginated_sync_and_catalogued_download(catalog, monkeypatch):
    from m2_api import resources as r

    c, user = catalog
    monkeypatch.delenv("M2_STAGING_DATABASE_URL")
    files = Mock(spec=["list", "get", "get_media", "export_media"])
    entry = dict(id="file_A", name="Kit.pdf", mimeType="application/pdf", size="4")
    doc = dict(id="file_B", name="合約", mimeType="application/vnd.google-apps.document")
    pages = [{"files": [entry, {**entry, "name": "ignored.exe"}], "nextPageToken": "next"},
             {"files": [doc]}]
    files.list.return_value.execute.side_effect = pages * 2
    files.get.return_value.execute.return_value = {"size": "4"}
    files.get_media.return_value.execute.return_value = b"test"
    files.export_media.return_value.execute.return_value = b"document"
    service = Mock(spec=["files"])
    service.files.return_value = files
    monkeypatch.setattr(r.drive, "service", lambda: service)
    url = ROOT + "/forms"
    assert c.post(url + "/folder", json={"folder": "bad'id"}).status_code == 422
    link = "https://drive.google.com/drive/u/0/folders/test_ID?usp=sharing"
    assert c.post(url + "/folder", json={"folder": link}).json()["folder"] == "test_ID"
    fields = {"category": "Sales Kit"}
    assert c.post(url + "/sync", json=fields).json() == {"added": 2, "skipped": 1}
    assert "test_ID" in files.list.call_args.kwargs["q"]
    assert files.list.call_args.kwargs["pageToken"] == "next"
    assert c.post(url + "/sync", json=fields).json()["added"] == 0
    user["role"] = "Member"
    catalog = c.get(url).json()
    assert not catalog["folder"] and len(catalog["forms"]) == 2
    assert c.post(url + "/download", json={"id": "file_A"}).status_code == 404
    files.get.assert_not_called()
    for row in catalog["forms"]:
        resp = c.post(url + "/download", json={"id": row["id"]})
        assert resp.content == (b"document" if row["filename"] == "合約.pdf" else b"test")
    monkeypatch.setenv("M2_STAGING_DATABASE_URL", "isolated")
    assert c.post(url + "/download", json={"id": row["id"]}).status_code == 403
    assert all("url" not in form for form in c.get(url).json()["forms"])


def test_underwriting_choices_matches_and_manual_fallback(client):
    c, _ = client
    url = ROOT + "/underwriting"
    data = c.get(url).json()
    assert "內部參考" in data["disclaimer"] and len(data["diseases"]) >= 30
    for disease in data["diseases"]:
        assert "scenarios" not in disease
        answers = {q["id"]: q["options"][0]["value"] for q in disease["questions"]}
        result = c.post(url, json=dict(disease=disease["id"], answers=answers)).json()
        assert len(result["scenarios"][0]["outcomes"]) == 5
    answers = dict(type="iron", years="gt2", status="clear", complication="no")
    body = dict(disease="anaemia", answers=answers, client="陳生")
    result = c.post(url, json=body).json()
    first = result["scenarios"][0]
    assert result["automatic"] and first["id"] == "iron_gt2_clear"
    assert "陳生" in first["summary"] and "非正式核保" in first["summary"]
    answers["years"] = "le2"
    result = c.post(url, json=body).json()
    assert not result["automatic"] and len(result["scenarios"]) > 1
    answers["years"] = "invalid"
    assert c.post(url, json=body).status_code == 422


def test_selected_package_summary_and_offline_pdf(client, monkeypatch, tmp_path):
    from m2_api import resources as r

    c, user = client
    url = ROOT + "/recruit"
    packages = c.get(url).json()
    assert len(packages["gates"]) == 4 and packages["companies"]["fwd"]["is_home"]
    assert c.post(url, json={"companies": ["fwd"]}).status_code == 422
    summary = c.post(url, json=dict(companies=["aia"], prospect="Alex")).json()["summary"]
    assert "Alex" in summary and user["username"] in summary
    assert "友邦 AIA（" in summary and packages["companies"]["manulife"]["package"] not in summary
    body = dict(page="recruit", client="Alex", text=summary)
    monkeypatch.setenv("TIM_TEAM_FONT_CACHE", str(tmp_path))
    monkeypatch.setattr(r.client_pdf, "_FONT_CANDIDATES", [])
    assert c.post(ROOT + "/report", json=body).content.startswith(b"%PDF")
