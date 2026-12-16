"""Offline proposal API checks; no database, Sheets or remote font resolver."""

import base64
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pymupdf
import pytest

from m2_api import proposals
from tt_core import client_pdf


@pytest.fixture
def client(monkeypatch):
    class NoSheets:
        @staticmethod
        def get_quarterly_catalog(*args):
            pytest.fail("attempted a legacy Sheets lookup")

    monkeypatch.setitem(sys.modules, "tt_core.data", NoSheets)
    monkeypatch.setattr(client_pdf, "urlopen", lambda *a, **kw: pytest.fail("font download"))
    monkeypatch.setattr("m2_api.resources.get_quarterly_catalog", proposals.proposal_offers.default_catalog)
    app = FastAPI()
    app.include_router(proposals.router, prefix="/api")
    app.dependency_overrides[proposals.current_user] = lambda: {"username": "Demo"}
    with TestClient(app, base_url="http://testserver/api/proposals") as test_client:
        yield test_client


PERSON = {"client_name": "測試", "gender": "男", "age": 30, "occupation": "教師"}
MEDICAL = {**PERSON, "kind": "full_protection", "medical_id": "veasy", "medical_level": "標準"}
SAVING = {**PERSON, "kind": "saving", "purpose": "教育基金", "saving_id": "yingju5"}


def test_requires_signed_in_user(client):
    client.app.dependency_overrides.clear()
    assert client.get("catalog").status_code == 401
    for route in ("preview", "pdf"):
        assert client.post(route, json=MEDICAL).status_code == 401


def test_catalog_and_combined_quote(client):
    catalog = client.get("catalog").json()
    assert len(catalog["purposes"]) == 4
    assert {p["id"] for p in catalog["saving"]} == {"yingju5", "zhiying_v", "yingshuoyue"}
    prime = next(p for p in catalog["medical"] if p["id"] == "vprime")
    assert "特等" in prime["levels"] and 16000 in prime["deductibles"]
    draft = dict(MEDICAL, ci_id="ci_advanced", ci_annual_hkd=29238, ci_pay_term=15,
                 ci_sa_usd=128000, accident_id="life_accident_rider", accident_annual_hkd=1200,
                 life_id="chengyu_term", life_pay_term=10, life_sa_hkd=2000000, life_annual_hkd=9000)
    plan = client.post("preview", json=draft).json()
    assert plan["ready"] and plan["total_annual_hkd"] == 5745 + 29238 + 1200 + 9000
    med, ci, accident, life = plan["sections"]
    assert med["premium_source"] == "table" and med["premium_annual_hkd"] == 5745
    assert ci["options"]["pay_term"] == 15 and ci["highlights"]
    assert accident["options"]["sa_hkd"] == 800000
    assert life["options"]["sa_hkd"] == 2000000
    assert "測試" in plan["whatsapp"] and "危疾" in plan["whatsapp"]
    assert len(plan["summary_rows"]) == 4


def test_manual_and_missing_premiums(client):
    manual = dict(MEDICAL, medical_id="vsmartstaff", medical_level="智．升計劃")
    for draft in (manual, dict(MEDICAL, medical_id="gba_op", medical_level="家庭計劃A", age=10)):
        plan = client.post("preview", json=draft).json()
        assert plan["gaps"] and not plan["ready"] and not plan["whatsapp"]
        assert client.post("pdf", json=draft).status_code == 422
    plan = client.post("preview", json=dict(manual, medical_annual_hkd=4800)).json()
    assert plan["ready"] and plan["total_annual_hkd"] == 4800


@pytest.mark.parametrize("draft", [
    dict(MEDICAL, age=81), dict(MEDICAL, medical_id="ci_advanced"),
    dict(MEDICAL, medical_deductible=16000), dict(MEDICAL, medical_level="未知"),
    dict(MEDICAL, medical_annual_hkd=123), dict(MEDICAL, life_id="chengyu_term", life_pay_term=15),
    dict(MEDICAL, ci_id="ci_easy", ci_sa_usd=1), dict(MEDICAL, ci_id="ci_easy", ci_annual_hkd=-1),
    dict(MEDICAL, agent="Other"), dict(MEDICAL, sections=[]), dict(PERSON, kind="full_protection"),
    SAVING, dict(SAVING, annual_usd=10000), dict(SAVING, illustration={"annual_usd": 1}),
    dict(SAVING, pdf_base64="%%%"), dict(SAVING, pdf_base64="JVBERi0="),
    dict(SAVING, saving_id="zhiying_v", annual_hkd=10000),
])
def test_invalid_drafts(client, draft):
    assert client.post("preview", json=draft).status_code == 422


def test_bounded_upload(client):
    body = dict(SAVING, pdf_base64="a" * (proposals.MAX_ENCODED + 8192))
    assert client.post("preview", json=body).status_code == 413


def test_saving_currencies(client):
    hkd = dict(SAVING, saving_id="yingshuoyue", annual_hkd=60000)
    usd = dict(SAVING, saving_id="zhiying_v", annual_usd=10000)
    for draft, total in ((hkd, 60000), (usd, 78500)):
        plan = client.post("preview", json=draft).json()
        assert plan["ready"] and plan["total_annual_hkd"] == total
        assert plan["sections"][0]["goals"]


def test_official_values_and_withdrawal_timeline(client):
    path = Path(__file__).parents[2] / "tests/fixtures/yingju/yingju_7700_edu.pdf"
    draft = dict(SAVING, pdf_base64=base64.b64encode(path.read_bytes()).decode("ascii"))
    plan = client.post("preview", json=draft).json()
    assert plan["illustration_ok"] and plan["client"]["age"] == 1
    section = plan["sections"][0]
    assert section["options"]["annual_usd"] == 7700
    assert section["illustration"]["withdraw_usd"] == 12800
    assert section["options"]["withdraw_years"] == 4
    assert section["visual"]["value_table"] and len(section["visual"]["steps"]) == 4
    assert "pdf_base64" not in plan


def test_real_pdf_and_no_remote_font_fallback(client, monkeypatch, tmp_path):
    monkeypatch.setattr(client_pdf, "_FONT_CANDIDATES", [])
    monkeypatch.setenv("TIM_TEAM_FONT_CACHE", str(tmp_path))
    response = client.post("pdf", json=MEDICAL)
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    with pymupdf.open(stream=response.content, filetype="pdf") as doc:
        assert len(doc) >= 3
        assert "Demo" in doc[0].get_text()
        assert "測試" in doc[0].get_text()
        assert "5,745" in doc[1].get_text()
