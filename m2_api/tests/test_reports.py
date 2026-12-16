"""Synthetic files and a disposable schema only. No Drive or Sheets requests."""

import base64
import io
import os
from datetime import date
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

DSN = os.getenv("M2_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable M2_TEST_DATABASE_URL")


@pytest.fixture
def workspace(monkeypatch):
    import psycopg
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row
    from m2_api import reports

    schema = "reports_" + uuid4().hex
    monkeypatch.setenv("M2_STAGING_DATABASE_URL", "test")
    monkeypatch.setattr(reports.drive, "service", lambda: pytest.fail("Unexpected Drive access"))

    def connect():
        return psycopg.connect(DSN, options=f"-csearch_path={schema}", row_factory=dict_row)

    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            with connect() as db:
                for file in ("schema.sql", "reports.sql", "reports.sql"):
                    db.execute((Path(__file__).parents[1] / file).read_text())
                db.execute("""INSERT INTO m2_users(username,password_hash,role,active) VALUES
                              ('Manager','pbkdf2_sha256$test','Leader',true),
                              ('Manager2','pbkdf2_sha256$test','Leader',true),
                              ('Amy','pbkdf2_sha256$test','Member',true),
                              ('Tim','pbkdf2_sha256$test','Member',true),
                              ('Ken','pbkdf2_sha256$test','Member',false),
                              ('Guest','pbkdf2_sha256$test','Guest',true)""")
                db.execute("""INSERT INTO m2_fyc VALUES ('Amy','2026-10',5), ('Tim','2026-10',9),
                              ('Tim','YTD',99), ('Tim','MDRT_2027',88)""")
            monkeypatch.setattr(reports, "connection", connect)
            app = FastAPI()
            app.include_router(reports.router, prefix="/api")
            user = {"username": "Manager", "role": "Leader"}
            app.dependency_overrides[reports.current_user] = lambda: user
            with TestClient(app) as client:
                yield client, connect, user
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def upload(client, raw, name="daily.csv", kind="daily", month="2026-10"):
    content = base64.b64encode(raw.encode() if isinstance(raw, str) else raw).decode()
    return client.post("/api/reports/preview", json=dict(
        kind=kind, month=month, filename=name, content=content,
    ))


def confirm(client, token, **extra):
    return client.post("/api/reports/confirm", json={"token": token, "confirm": True, **extra})


def agent(client, username, code):
    return client.put("/api/reports/agent", json={"username": username, "code": code})


def balances(connect):
    with connect() as db:
        rows = db.execute("SELECT * FROM m2_fyc").fetchall()
        return {(r["owner"], r["month"]): r["amount"] for r in rows}


def test_leaders_only(workspace):
    client, connect, user = workspace
    before = balances(connect)
    token = upload(client, "Agent Name,MTD_Comp_FYC\nTim,777").json()["token"]
    user["username"] = "Manager2"
    assert confirm(client, token).status_code == 409
    user.update(username="Tim", role="Member")
    assert client.get("/api/reports").status_code == 403
    assert agent(client, "Tim", "12345").status_code == 403
    assert upload(client, "Agent Name,MTD_Comp_FYC\nTim,7").status_code == 403
    assert confirm(client, token).status_code == 403
    assert balances(connect) == before


def test_partial_daily_preview_confirms_only_matched_completion(workspace):
    client, connect, _ = workspace
    before = balances(connect)
    assert agent(client, "Tim", "00123").status_code == 200
    assert agent(client, "Amy", "00123").status_code == 409
    for name in ("Manager", "Ken", "Guest"):
        assert agent(client, name, "999").status_code == 422
    response = upload(client, """Agent Name,Agent Code,MTD_Sub_FYC,YTD Completion,MTD_Comp_FYC,Month
Tim,00123,50000,92000,"HK$12,345.50",2026/10
Tim,00123,50000,92000,12345.5,202610
Tim,00123,50000,92000,0,2026-11
Outside Person,99231,80000,123,77666,2026-10
Amy,99999,400,50,123,2026-10
Amy,00123,400,50,123,2026-10
Am,,50,10,2,2026-10
Ken,,50,10,2,2026-10
Manager,,50,10,2,2026-10
Guest,,50,10,2,2026-10
Amy,,50,10,bad,2026-10
Amy,,50,10,10,2026-13
Amy,,50,10,,2026-10
""")
    assert response.status_code == 200
    preview = response.json()
    assert preview["unmatched"] == 7 and preview["invalid"] == 3
    assert preview["changes"] == [
        dict(username="Tim", code="00123", month="2026-10", amount="12345.50", previous="9.00"),
        dict(username="Tim", code="00123", month="2026-11", amount="0.00", previous=None),
    ]
    assert all(x not in response.text for x in ("Outside Person", "99231", "77666"))
    assert balances(connect) == before
    assert not client.get("/api/reports").json()["history"]
    token = preview["token"]
    assert confirm(client, token, confirm=False).status_code == 422
    assert confirm(client, token, changes=[]).status_code == 422
    assert confirm(client, token).json()["updated"] == 2
    assert confirm(client, token).status_code == 409
    assert balances(connect) == before | {("Tim", "2026-10"): 12345.5, ("Tim", "2026-11"): 0}
    history = client.get("/api/reports").json()["history"]
    assert len(history) == 1 and history[0]["periods"] == ["2026-10", "2026-11"]


def test_invalid_and_ambiguous_reports(workspace, monkeypatch):
    from m2_api import reports

    client, connect, _ = workspace
    before = balances(connect)
    for title in ("MTD_Sub_FYC", "Monthly Submission", "YTD_Comp_FYC", "Submission FYC", "FYC",
                  "Total Credit eligible for MDRT", "MTD_Comp_FYC,MTD_Comp_FYC"):
        assert upload(client, f"Agent Name,{title}\nTim,100").status_code == 422
    assert upload(client, "Agent Name,Monthly Completion\nTim,1\nTim,2").status_code == 422
    assert upload(client, "Agent Name,Monthly Completion\nTim,1", month="2026-13").status_code == 422
    assert upload(client, "invalid", "bad.xlsx").status_code == 422
    assert upload(client, b"", "empty.csv").status_code == 422
    assert upload(client, "Agent Name,MTD_Comp_FYC\nTim,100", kind="mdrt").status_code == 422
    assert upload(client, "Agent Name,Monthly Completion\nOther,1").json()["token"] is None
    assert client.post("/api/reports/preview", json={"kind": "daily", "content": "!"}).status_code == 422
    monkeypatch.setattr(reports, "MAX_BYTES", 5)
    assert upload(client, "Agent Name,Monthly Completion\nTim,1").status_code == 422
    assert balances(connect) == before


def test_excel_cover_and_actual_dates(workspace):
    from openpyxl import Workbook

    client, connect, _ = workspace
    out = io.BytesIO()
    book = Workbook()
    book.active.append(["Cover"])
    sheet = book.create_sheet()
    sheet.append(["Iris"])
    sheet.append(["Agent Name", "Month", "Monthly Submission", "Monthly Completion"])
    sheet.append(["tim", date(2026, 9, 1), 900, 80])
    sheet.append(["Amy", None, 950, 50])
    book.save(out)
    result = upload(client, out.getvalue(), "report.xlsx").json()
    assert confirm(client, result["token"]).status_code == 200
    assert balances(connect)["Tim", "2026-09"] == 80
    assert balances(connect)["Amy", "2026-10"] == 50


def test_mdrt_pdf_text_only_and_separate_from_fyc(workspace):
    from fpdf import FPDF

    client, connect, _ = workspace
    before = balances(connect)
    agent(client, "Tim", "30947")

    def pdf(heading):
        doc = FPDF()
        doc.add_page()
        doc.set_font("Helvetica", size=10)
        for i, text in enumerate([heading, "Tim 30947 398,944", "Other 59164 162,848"]):
            doc.text(12, 20 + 12 * i, text)
        return bytes(doc.output())

    raw = pdf("Agent Name Agent Code Total Credit eligible for MDRT")
    assert upload(client, raw, "report.pdf").status_code == 422
    assert upload(client, pdf("Other"), "mdrt.pdf", "mdrt").status_code == 422
    data = upload(client, raw, "report.pdf", "mdrt").json()
    assert data["unmatched"] == 1 and "Other" not in str(data)
    assert data["changes"][0]["month"] == "MDRT_2027"
    assert confirm(client, data["token"]).status_code == 200
    assert balances(connect) == before | {("Tim", "MDRT_2027"): 398944}


def test_mdrt_positioned_pdf_selects_eligible_credit_not_last_amount(workspace):
    from fpdf import FPDF

    client, connect, _ = workspace
    agent(client, "Tim", "30947")
    agent(client, "Amy", "12345")
    doc = FPDF()
    doc.add_page()
    doc.set_font("Helvetica", size=9)
    for x, title, tim, amy in [
        (8, "Agent Code", "30947", "12345"),
        (38, "Agent Name", "Tim", "Amy"),
        (68, "Plan Bonus", "350,000", "999"),
        (98, "Total Credit eligible for MDRT", "398,944", ""),
        (160, "Remaining", "113,856", "200,000"),
    ]:
        doc.text(x, 20, title)
        doc.text(x, 30, tim)
        doc.text(x, 40, amy)
    data = upload(client, bytes(doc.output()), "progress.pdf", "mdrt").json()
    assert [(c["username"], c["amount"]) for c in data["changes"]] == [("Tim", "398944.00")]
    assert confirm(client, data["token"]).status_code == 200
    assert balances(connect)["Tim", "MDRT_2027"] == 398944


def test_stale_preview_expiry_and_atomic_rollback(workspace):
    client, connect, _ = workspace
    csv = "Agent Name,Monthly Completion\nAmy,50\nTim,90"
    first = upload(client, csv).json()["token"]
    token = upload(client, csv).json()["token"]
    assert confirm(client, first).status_code == 409
    with connect() as db:
        db.execute("UPDATE m2_fyc SET amount=17 WHERE owner='Tim' AND month='2026-10'")
    assert confirm(client, token).status_code == 409
    assert balances(connect)["Amy", "2026-10"] == 5
    token = upload(client, csv).json()["token"]
    with connect() as db:
        db.execute("UPDATE m2_report_previews SET expires_at=now()")
    assert confirm(client, token).status_code == 409
    token = upload(client, csv).json()["token"]
    agent(client, "Tim", "12345")
    assert confirm(client, token).status_code == 409
    token = upload(client, csv).json()["token"]
    with connect() as db:
        db.execute("UPDATE m2_users SET active=false WHERE username='Tim'")
    assert confirm(client, token).status_code == 409
    assert balances(connect)["Amy", "2026-10"] == 5
    assert not client.get("/api/reports").json()["history"]


def test_drive_only_configured_inbox_and_never_staging(workspace, monkeypatch):
    from m2_api import reports
    from googleapiclient import http

    client, connect, _ = workspace
    before = balances(connect)
    monkeypatch.setenv("M2_DRIVE_SERVICE_ACCOUNT_JSON", "synthetic")
    monkeypatch.setenv("M2_MDRT_DRIVE_FOLDER_ID", "configured")
    payload = {"kind": "mdrt", "source": "drive"}
    assert not client.get("/api/reports").json()["drive"]["mdrt"]
    assert client.post("/api/reports/preview", json=payload).status_code == 409
    monkeypatch.delenv("M2_STAGING_DATABASE_URL")
    monkeypatch.delenv("M2_IRIS_DRIVE_FOLDER_ID", raising=False)
    assert client.get("/api/reports").json()["drive"] == {"daily": False, "mdrt": True}
    assert client.post("/api/reports/preview", json={**payload, "file_id": "other"}).status_code == 422
    raw = b"Agent Name,Total Credit eligible for MDRT\nTim,232"
    service = Mock()
    files = service.return_value.files.return_value
    files.list.return_value.execute.return_value = {"files": [
        {"id": "x", "name": "notes.txt"}, {"id": "y", "name": "report.csv", "size": str(len(raw))},
    ]}
    monkeypatch.setattr(reports.drive, "service", service)
    download = Mock()
    download.next_chunk.return_value = (None, True)

    def fake_download(buf, request, chunksize):
        buf.write(raw)
        return download

    monkeypatch.setattr(http, "MediaIoBaseDownload", fake_download)
    preview = client.post("/api/reports/preview", json=payload).json()
    assert files.list.call_args.kwargs["q"] == "'configured' in parents and trashed=false"
    files.get_media.assert_called_once_with(fileId="y", supportsAllDrives=True)
    assert balances(connect) == before
    assert confirm(client, preview["token"]).json()["source"] == "drive"
    assert balances(connect) == before | {("Tim", "MDRT_2027"): 232}
    service.assert_called_once()
