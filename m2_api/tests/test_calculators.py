"""Exercise the calculator router without a database or external services."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from m2_api import auth, calculators
from tt_core import cashflow, client_pdf, medical_finance, pfin

URL = "/api/calculators"
CASH = dict(page="cashflow", values={"work": 20000, "income_extra_2": 800, "mpf": 1000, "debt": 500})
GAP = dict(page="gap", monthly_income=25000, targets={"危疾保險": 500000}, policies=[
    {"保單類型": "人壽保險", "保險公司": "甲", "保額": 2000000, "保費": 700},
    {"保單類型": "人壽保險", "保額": 400000, "保費": 100},
    {"保單類型": "危疾保險", "保額": 100000, "保費": 300},
    {"保單類型": "其他", "保額": 999999, "保費": 50},
])
MED = dict(page="medical", start_age=30, gender="女", plan_id="vprime", level="特等",
           deductible=25000, inflation_pct=3, end_age=90)
PFIN = dict(page="pfin", premium_usd=400000, bank_id="za-bank", interest_rate_pct=5.1,
            ltv_pct=85, apply_promotion=False, scenario="pessimistic")


@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    app.include_router(calculators.router, prefix="/api")
    app.dependency_overrides[auth.session] = lambda: {"username": "測試顧問", "must_change": False}
    monkeypatch.setattr(client_pdf, "urlopen", lambda *a, **kw: pytest.fail("Unexpected font download"))
    with TestClient(app) as http:
        yield http


def test_all_routes_require_current_user(client):
    for status, overrides in [
        (401, {}), (403, {auth.session: lambda: {"must_change": True}}),
    ]:
        client.app.dependency_overrides = overrides
        assert client.get(URL + "/catalog").status_code == status
        for path in (URL, URL + "/pdf"):
            assert client.post(path, json=CASH).status_code == status


def test_catalog(client):
    data = client.get(URL + "/catalog").json()
    assert data["income"] == cashflow.INCOME_ITEMS
    assert data["expenses"] == cashflow.EXPENSE_ITEMS
    assert [b["id"] for b in data["banks"]] == [b["id"] for b in pfin.list_banks()]
    assert {p["id"] for p in data["plans"]} == set(medical_finance.PLAN_CATALOG)
    assert next(p for p in data["plans"] if p["id"] == "gba_op")["max_age"] == 79


def test_cashflow_breakdown_and_deficit(client):
    data = client.post(URL, json={**CASH, "client": "陳生"}).json()
    assert data["result"] == dict(income=20800, expense=1500, cashflow=19300,
                                  hint=cashflow.budget_suggestion(19300))
    assert "陳生" in data["whatsapp"] and "自訂 2" in data["whatsapp"]
    deficit = client.post(URL, json={**CASH, "values": {"household": 350}}).json()["result"]
    assert deficit["cashflow"] == -350 and "暫緩" in deficit["hint"]


def test_gap_custom_targets_and_four_pillars(client):
    result = client.post(URL, json=GAP).json()["result"]
    assert result["summary"]["ready"] == 1
    assert [p["status"] for p in result["pillars"]] == ["ok", "short", "missing", "missing"]
    assert result["gaps"][0]["保單數"] == 2
    assert result["total_have"] == 2500000
    assert result["total_gap"] == 600000 + 400000 + 1000000 + 900000
    assert result["total_prem"] == 1150  # includes 其他, unlike cover


def test_medical_matches_table_and_preserves_plan_floor(client):
    data = client.post(URL, json=MED).json()
    expected = medical_finance.min_annual_savings_usd(
        start_age=30, gender="女", inflation=.03, end_age=90, plan_id="vprime", level="特等", deductible=25000,
    )
    assert data["result"]["withdrawals"] == expected["withdrawals"]
    assert data["whatsapp"] == medical_finance.whatsapp_summary(expected)
    low = client.post(URL, json={**MED, "plan_id": "gba_op", "level": "計劃1", "deductible": 0,
                                "end_age": 79, "inflation_pct": 0}).json()["result"]
    assert low["floor_applied"] and low["annual_prem_usd"] == medical_finance.MIN_ANNUAL_SAVINGS_USD
    assert low["withdrawals"][-1]["premium_hkd"] > 0


def test_financing_overrides_and_year_table(client):
    data = client.post(URL, json=PFIN).json()
    expected = pfin.compute_financing(400000, "za-bank", interest_rate_pct=5.1, ltv=.85,
                                      apply_promotion=False, scenario="pessimistic")
    assert data["result"]["years"] == expected["years"]
    assert data["result"]["summary"]["discount_usd"] == 0
    assert data["whatsapp"] == pfin.whatsapp_summary(expected)


@pytest.mark.parametrize("body", [
    {**CASH, "values": {"work": -5}}, {**CASH, "values": {"salary": 10000}},
    {**GAP, "policies": [{"保單類型": "無效"}]}, {**GAP, "targets": {"醫療保險": -1}},
    {**MED, "plan_id": "unknown"}, {**MED, "deductible": 1}, {**MED, "inflation_pct": 6},
    {**MED, "plan_id": "gba_op", "level": "家庭計劃A", "deductible": 0, "end_age": 80},
    {**PFIN, "bank_id": "unknown"}, {**PFIN, "scenario": "unknown"}, {**PFIN, "ltv_pct": 99},
    {**PFIN, "result": {"premium_usd": 1}},
])
def test_invalid_inputs_rejected_for_both_formats(client, body):
    for path in (URL, URL + "/pdf"):
        assert client.post(path, json=body).status_code == 422


def test_missing_local_font(client, monkeypatch):
    monkeypatch.setattr(client_pdf, "_FONT_CANDIDATES", [])
    assert client.post(URL + "/pdf", json=CASH).status_code == 503


@pytest.mark.parametrize("body", [CASH, GAP, MED, PFIN], ids=lambda b: b["page"])
def test_local_pdf(client, body):
    if not any(Path(path).is_file() for path in client_pdf._FONT_CANDIDATES if path):
        pytest.skip("Needs local CJK font")
    response = client.post(URL + "/pdf", json={**body, "client": "陳生"})
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
