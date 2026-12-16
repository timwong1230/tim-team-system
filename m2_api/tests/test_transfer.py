"""Synthetic CSVs only. PostgreSQL tests never use the application DSN."""
import csv
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from m2_api import transfer
from tt_core import customers, passwords
from tt_core.constants import SHEET_SCHEMAS, TRACK_SALES


OWNER = "ExampleUser"
LINK = dict(username=OWNER, customer_id="00019", case_id="opaque-7")
TYPE = "見面 (1分)"
PRIVATE = "不公開,\nprivate example"
HASH = passwords.hash_password("only-for-test", iterations=100)


@pytest.fixture
def rows():
    return {
        "users": [dict(username=OWNER, role="Member", password=HASH, recruit="2.0")],
        "prospects": [
            dict(**LINK, id="p", list_type="sales", name="ClientExample", fyc="1,000.50",
                 factfind=PRIVATE, coverage="coverage-example", selling_products='{"sample": 1}',
                 proposal_url="https://example.invalid/private", created_at="2024-01-01"),
            dict(username=OWNER, id="9007199254740993.0", list_type="recruit", name="ClientExample"),
        ],
        "activities": [
            dict(**LINK, id="43.0", date="2024-01-02", type=TYPE, points="1.0",
                 timestamp="2024-01-02 08:30:00", note="old-private"),
            dict(username=OWNER, id="1.0", date="31/12/2023", type="legacy", points=2,
                 note=PRIVATE),
        ],
        "followups": [
            dict(**LINK, id="43", person="ClientExample", track=TRACK_SALES,
                 status="open", stage="3Q", act_type=TYPE, activity_id="043",
                 act_date="2024-01-02", next_action="private-action", next_date="2024/1/4",
                 created_at="2/1/2024 8:30:00 AM", note=PRIVATE),
            dict(**LINK, id="prior", person="ClientExample", track=TRACK_SALES,
                 status="done", outcome="改期", act_date="2023-12-01",
                 created_at="2023-12-02", updated_at="2024-01-05"),
            dict(username=OWNER, id="1", person="ClientExample", track=TRACK_SALES,
                 status="paused", created_at="2023-12-31T16:30:00Z", outcome="暫停跟進"),
        ],
        "monthly_fyc": [
            dict(username=OWNER, id=i, month=m, amount="1,234.56", updated_at="2024-1-1")
            for i, m in enumerate(("2024-01", "YTD", "MDRT_2027"), 1)
        ],
    }


def write(directory, rows):
    for name, records in rows.items():
        with (directory / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=SHEET_SCHEMAS[name])
            writer.writeheader()
            writer.writerows(records)
    return str(directory)


@pytest.fixture
def db(monkeypatch):
    dsn = os.getenv("M2_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("set M2_TEST_DATABASE_URL to a disposable PostgreSQL test database")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema = "transfer_" + uuid4().hex
    isolated = make_conninfo(dsn, options=f"-csearch_path={schema}")
    monkeypatch.setenv("M2_DATABASE_URL", isolated)
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            with psycopg.connect(isolated, autocommit=True) as conn:
                assert conn.execute("SELECT current_schema()").fetchone() == (schema,)
                from m2_api.db import install
                install(conn)
                yield conn
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_default_offline_cli(tmp_path, rows):
    result = subprocess.run(
        [sys.executable, "-m", "m2_api.transfer", "import", write(tmp_path, rows)],
        env={**os.environ, "M2_DATABASE_URL": "not-a-real-dsn"},
        capture_output=True, text=True, check=True,
    )
    assert result.stdout.strip() == "dry run m2_users=1 m2_cases=3 m2_events=4 m2_fyc=3"
    assert OWNER not in result.stderr
    with pytest.raises(SystemExit, match="2"):
        transfer.main(["import", str(tmp_path), "--app"])


@pytest.mark.parametrize("sheet,index,changes", [
    ("users", 0, dict(password="")),
    ("users", 0, dict(password="pbkdf2_sha256$broken")),
    ("users", 0, dict(role="Guest")),
    ("users", 0, dict(role="admin")),
    ("prospects", 0, dict(username="unknown")),
    ("prospects", 0, dict(list_type="recruit")),
    ("prospects", 0, dict(customer_id="wrong")),
    ("prospects", 0, dict(fyc="1.234")),
    ("prospects", 0, dict(quarter="5")),
    ("prospects", 0, dict(proposal_url="javascript:example")),
    ("prospects", 1, dict(case_id="opaque-7", customer_id="00019", list_type="sales")),
    ("activities", 0, dict(case_id="")),
    ("activities", 0, dict(id="01.00")),
    ("activities", 0, dict(timestamp="2024-02-31")),
    ("activities", 0, dict(timestamp="2024-01-02T12:00:00+08:65")),
    ("activities", 0, dict(points="1.5")),
    ("activities", 0, dict(date="2023-12-01")),
    ("activities", 0, dict(case_id="wrong")),
    ("activities", 1, dict(customer_id="a", case_id="unknown")),
    ("followups", 0, dict(activity_id="not-an-id")),
    ("followups", 0, dict(act_type="other")),
    ("followups", 0, dict(next_date="2024-01-01")),
    ("followups", 0, dict(next_date="2024-13-02")),
    ("followups", 1, dict(activity_id="43")),
    ("followups", 1, dict(status="open", next_date="2024-01-01", next_action="call")),
    ("followups", 2, dict(created_at="")),
    ("monthly_fyc", 0, dict(month="2024-13")),
    ("monthly_fyc", 1, dict(month="2024-01")),
    ("monthly_fyc", 2, dict(amount="NaN")),
])
def test_invalid_input_is_rejected_before_connecting(
        sheet, index, changes, rows, tmp_path, monkeypatch, capsys):
    rows[sheet][index].update(changes)
    monkeypatch.setattr(transfer, "connect", lambda: pytest.fail("database opened"))
    assert transfer.main(["import", write(tmp_path, rows), "--apply"]) == 1
    output = capsys.readouterr()
    assert ".csv:" in output.err and not output.out
    for secret in (HASH, OWNER, "ClientExample", "private", "opaque-7"):
        assert secret not in output.err


def test_csv_contract_and_duplicate_login(rows, tmp_path):
    rows["users"].append(dict(username=OWNER.lower(), password=HASH, role="Leader"))
    write(tmp_path, rows)
    with pytest.raises(transfer.TransferError, match="duplicate username"):
        transfer.Snapshot(tmp_path)
    rows["users"].pop()
    write(tmp_path, rows)
    path = tmp_path / "activities.csv"
    path.write_text("id,username,type,date,points,id\n")
    with pytest.raises(transfer.TransferError, match="columns"):
        transfer.Snapshot(tmp_path)
    path.unlink()
    with pytest.raises(transfer.TransferError, match="activities.csv"):
        transfer.Snapshot(tmp_path)


def test_links_are_scoped_and_not_inferred(rows, tmp_path):
    rows["users"].append(dict(username="Colleague", role="Member", password=HASH))
    rows["activities"][0]["username"] = "Colleague"
    write(tmp_path, rows)
    with pytest.raises(transfer.TransferError, match="missing or already linked"):
        transfer.Snapshot(tmp_path)
    rows["activities"][0]["username"] = OWNER
    rows["followups"][0]["id"] = "different-id"
    rows["activities"].append(dict(**LINK, id="extra", type=TYPE, points=1, date="2024-01-02"))
    write(tmp_path, rows)
    data = transfer.Snapshot(tmp_path)
    assert data.events[OWNER, "43"]["note"].startswith(PRIVATE)
    assert data.events[OWNER, "extra"]["case_id"] == "opaque-7"
    assert sum(event["points"] or 0 for event in data.events.values()) == 4


def test_only_ambiguous_current_reminder_rejected(rows, tmp_path):
    rows["followups"].append(dict(rows["followups"][1], id="another"))
    rows["followups"].reverse()
    write(tmp_path, rows)
    assert transfer.Snapshot(tmp_path).cases[OWNER, "opaque-7"]["status"] == "open"
    rows["followups"].pop()
    write(tmp_path, rows)
    with pytest.raises(transfer.TransferError, match="ambiguous"):
        transfer.Snapshot(tmp_path)


def test_postgres_import_and_reports(db, rows, tmp_path, capsys):
    rows["users"].extend([
        dict(username="Starter", password="1234.0", role="Member"),
        dict(username="LeaderExample", password=passwords.hash_password("admin123", iterations=100),
             role="Leader"),
        dict(username="Guest", password=HASH, role="Member"),
        dict(username="Wilson", password=HASH, role="Member"),
        dict(username="Temporary", password="test-secret", must_change="TRUE", role="Member"),
    ])
    rows["activities"].append(dict(username="Wilson", id="zz", type="=1+1", points=3, date="2024-01-01"))
    source = write(tmp_path, rows)
    assert transfer.main(["import", source]) == 0
    assert db.execute("SELECT count(*) FROM m2_users").fetchone() == (0,)
    assert transfer.main(["import", source, "--apply"]) == 0
    users = {name: (digest, role, active, change, recruit)
             for name, digest, role, active, change, recruit in db.execute(
                 "SELECT username,password_hash,role,active,must_change,recruit FROM m2_users")}
    assert users[OWNER] == (HASH, "Member", True, False, 2)
    assert users["Guest"][1:3] == ("Guest", False)
    assert users["Wilson"][2] is False
    for name, password in [("Starter", "1234"), ("LeaderExample", "admin123"), ("Temporary", "test-secret")]:
        assert users[name][3] is True
        assert passwords.is_hashed(users[name][0]) and passwords.verify_password(users[name][0], password)
    assert db.execute("""SELECT customer_id, status, stage, next_date, fyc, factfind, coverage,
                                proposal_url, selling_products FROM m2_cases WHERE case_id='opaque-7'"""
                      ).fetchone() == ("00019", "open", "3Q", date(2024, 1, 4), Decimal("1000.50"),
                                       PRIVATE, "coverage-example", "https://example.invalid/private",
                                       '{"sample": 1}')
    ids = set(db.execute("SELECT customer_id, case_id FROM m2_cases"))
    old_followup = customers.identity(rows["followups"][2])
    assert ids == {("00019", "opaque-7"), old_followup,
                   customers.identity(dict(username=OWNER, id="9007199254740993"), "prospects")}
    events = {rid: (case, act, created, points, note) for rid, case, act, created, points, note in
              db.execute("SELECT id, case_id, act_date, created_at, points, note FROM m2_events WHERE owner=%s",
                         (OWNER,))}
    assert set(events) == {"1", "followup:1", "43", "prior"}
    assert events["43"] == ("opaque-7", date(2024, 1, 2),
                            datetime(2024, 1, 2, 0, 30, tzinfo=timezone.utc), 1, PRIVATE + "\n\nold-private")
    assert events["1"][0] is None and events["1"][3:] == (2, PRIVATE)
    assert events["followup:1"][:2] == (old_followup[1], date(2024, 1, 1))
    assert events["followup:1"][3] is events["prior"][3] is None
    assert db.execute("SELECT count(*), sum(amount) FROM m2_fyc").fetchone() == (3, Decimal("3703.68"))
    assert transfer.main(["import", source, "--apply"]) == 1
    assert "not empty" in capsys.readouterr().err
    reports = tmp_path / "reports"
    assert transfer.main(["export", str(reports)]) == 0
    contents = {p.name: p.read_text(encoding="utf-8-sig") for p in reports.iterdir()}
    assert set(contents) == {"users.csv", "events.csv", "cases.csv", "monthly_fyc.csv"}
    for private in ["password", "pbkdf2", "test-secret", "private", "ClientExample", "coverage-example"]:
        assert private not in str(contents)
    assert "'=1+1" in contents["events.csv"]
    assert "2024-01-02 08:30:00+08:00" in contents["events.csv"]
    assert transfer.main(["export", str(reports)]) == 1
    assert contents == {p.name: p.read_text(encoding="utf-8-sig") for p in reports.iterdir()}


def test_postgres_failure_rolls_back_and_redacts(db, rows, tmp_path, capsys):
    # Force failure in the very last table after inserts have already succeeded.
    db.execute("ALTER TABLE m2_fyc ADD CONSTRAINT reject_test CHECK (month <> 'MDRT_2027')")
    assert transfer.main(["import", write(tmp_path, rows), "--apply"]) == 1
    assert db.execute("""SELECT (SELECT count(*) FROM m2_users), (SELECT count(*) FROM m2_cases),
                                (SELECT count(*) FROM m2_events), (SELECT count(*) FROM m2_fyc)"""
                      ).fetchone() == (0, 0, 0, 0)
    err = capsys.readouterr().err
    assert OWNER not in err and "MDRT_2027" not in err and "Transfer failed" in err


def test_reconcile_checks_values_without_showing_private_data(db, rows, tmp_path, capsys):
    rows["users"][0].update(password="test-only-account", team="Team A", avatar="legacy-avatar")
    rows["prospects"][0].update(year="2027", quarter="2", recruit_category="Category")
    source = write(tmp_path, rows)
    assert transfer.main(["import", source, "--apply"]) == 0
    assert transfer.main(["verify", source]) == 0
    assert db.execute("SELECT team,avatar FROM m2_users").fetchone() == ("Team A", "legacy-avatar")
    assert db.execute("SELECT year,quarter,recruit_category FROM m2_cases WHERE year IS NOT NULL").fetchone() == (
        2027, 2, "Category")
    db.execute("UPDATE m2_fyc SET amount=amount+1 WHERE month='YTD'")
    db.execute("UPDATE m2_fyc SET amount=amount-1 WHERE month='2024-01'")
    assert transfer.main(["verify", source]) == 1
    result = capsys.readouterr()
    assert "m2_fyc: data mismatch" in result.err
    for value in [OWNER, "ClientExample", "test-only-account", "legacy-avatar", PRIVATE]:
        assert value not in result.err + result.out


def test_reconcile_before_commit_detects_silent_changes(db, rows, tmp_path, capsys):
    db.execute("""CREATE FUNCTION wrong_points() RETURNS trigger LANGUAGE plpgsql AS $$
                  BEGIN NEW.points := 0; RETURN NEW; END; $$""")
    db.execute("""CREATE TRIGGER changed BEFORE INSERT ON m2_events
                  FOR EACH ROW EXECUTE FUNCTION wrong_points()""")
    assert transfer.main(["import", write(tmp_path, rows), "--apply"]) == 1
    assert "m2_events: data mismatch" in capsys.readouterr().err
    assert db.execute("SELECT count(*) FROM m2_users").fetchone() == (0,)


def test_transfer_team_resources(db, rows, tmp_path, capsys):
    metadata = dict(doc_id="ref", title="Reference", uploaded_by=OWNER, pages=1, uploaded_at="2026-05-01")
    rows.update(
        common_forms=[dict(id="1", title="Form", filename="form.pdf", drive_file_id="file-1")],
        quarterly_offers=[dict(id="a", title="Product", quarter="Q1", kind="customer")],
        iris_agent_map=[dict(username=OWNER, iris_code="00a12")],
        system_settings=[dict(key="team_sc", value="HK$ 25,000", updated_at="2025-12-31 17:30Z")],
        coach_knowledge=[dict(**metadata, part=2, text="End"), dict(**metadata, part=1, text="Start" * 10)],
    )
    rows["monthly_fyc"][0]["source"] = "IRIS"
    source = write(tmp_path, rows)
    assert transfer.main(["import", source, "--apply"]) == 0
    assert transfer.main(["verify", source]) == 0
    assert db.execute("SELECT source FROM m2_fyc WHERE month='2024-01'").fetchone() == ("IRIS",)
    assert db.execute("SELECT year,amount FROM m2_team_sc").fetchone() == (2026, 25000)
    assert db.execute("SELECT code FROM m2_report_agents").fetchone() == ("00A12",)
    assert db.execute("SELECT body FROM m2_coach_documents").fetchone() == ("Start" * 10 + "\n\nEnd",)
    db.execute("DELETE FROM m2_common_forms")
    assert transfer.main(["verify", source]) == 1
    assert "m2_common_forms: count mismatch" in capsys.readouterr().err


def test_reject_unrelated_settings_and_staging(rows, tmp_path, monkeypatch, capsys):
    source = write(tmp_path, rows)
    monkeypatch.setenv("M2_DATABASE_URL", "not-a-real-dsn")
    monkeypatch.setenv("M2_STAGING_DATABASE_URL", "test")
    assert transfer.main(["import", source, "--apply"]) == 1
    assert "not available in staging" in capsys.readouterr().err
    rows["system_settings"] = [dict(key="other", value=PRIVATE)]
    assert transfer.main(["import", write(tmp_path, rows)]) == 1
    err = capsys.readouterr().err
    assert "only the team_sc" in err and PRIVATE not in err


def test_optional_catalog_cannot_be_silently_merged_or_ignored(db, rows, tmp_path, capsys):
    source = write(tmp_path, rows)
    db.execute("INSERT INTO m2_team_sc VALUES (2026, 7)")
    assert transfer.main(["import", source, "--apply"]) == 1
    assert "not empty" in capsys.readouterr().err
    db.execute("DELETE FROM m2_team_sc")
    assert transfer.main(["import", source, "--apply"]) == 0
    db.execute("INSERT INTO m2_team_sc VALUES (2026, 7)")
    assert transfer.main(["verify", source]) == 1
    assert "m2_team_sc: data mismatch" in capsys.readouterr().err


def test_postgres_refuses_busy_or_incomplete_schema(db, rows, tmp_path):
    args = ["import", write(tmp_path, rows), "--apply"]
    with db.transaction():
        db.execute("LOCK TABLE m2_sessions IN ROW EXCLUSIVE MODE")
        assert transfer.main(args) == 1
    db.execute("DROP TABLE m2_operations")
    assert transfer.main(args) == 1
    assert db.execute("SELECT count(*) FROM m2_users").fetchone() == (0,)


def test_postgres_export_cleans_up_partial_reports(db, tmp_path):
    db.execute("DROP TABLE m2_fyc")
    reports = tmp_path / "reports"
    assert transfer.main(["export", str(reports)]) == 1
    assert not reports.exists()
