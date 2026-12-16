import os
import secrets

import pytest


@pytest.mark.parametrize("field,value", [
    ("M2_DATABASE_URL", "existing-app"),
    ("M2_LOCAL_HTTP", "1"),
    ("M2_STAGING_DATABASE_URL", "dbname=postgres"),
    ("M2_STAGING_PASSWORD", "short"),
])
def test_reject_mixed_staging_config(monkeypatch, field, value):
    from m2_api import staging

    monkeypatch.delenv("M2_DATABASE_URL", raising=False)
    monkeypatch.delenv("M2_LOCAL_HTTP", raising=False)
    monkeypatch.setenv("M2_STAGING_DATABASE_URL", "dbname=m2_staging")
    monkeypatch.setenv("M2_STAGING_PASSWORD", secrets.token_hex(16))
    monkeypatch.setenv(field, value)
    monkeypatch.setattr(staging.psycopg, "connect", lambda *a, **kw: pytest.fail("unexpected database access"))
    with pytest.raises(RuntimeError):
        staging.configure()


def test_staging_restarts_preserve_work_and_rotate_password():
    dsn = os.getenv("M2_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("requires disposable M2_TEST_DATABASE_URL")
    import psycopg
    from m2_api import staging
    from tt_core.passwords import hash_password, verify_password

    with psycopg.connect(dsn) as conn, conn.transaction(force_rollback=True):
        assert not conn.execute("SELECT to_regnamespace('m2_sandbox')").fetchone()[0]
        password = secrets.token_hex(16)
        staging.initialize(conn, password)
        assert conn.execute("SELECT count(*) FROM m2_cases").fetchone() == (7,)
        conn.execute("UPDATE m2_cases SET coverage='demo change' WHERE case_id='demo-1'")
        # Simulate a P3 schema before restarting the same service on P4.
        conn.execute("ALTER TABLE m2_users DROP COLUMN demo_created, DROP COLUMN avatar")
        conn.execute("ALTER TABLE m2_cases DROP COLUMN year, DROP COLUMN quarter")
        conn.execute("INSERT INTO m2_sessions (token_hash, username, expires_at) VALUES ('example','Tim',now())")
        staging.initialize(conn, password)
        assert conn.execute("SELECT count(*) FROM m2_sessions").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM m2_cases WHERE year IS NULL AND quarter IS NULL").fetchone() == (7,)
        conn.execute("""INSERT INTO m2_users(username,role,password_hash,demo_created)
                        VALUES ('Extra','Member',%s,true)""", (hash_password(secrets.token_hex(16)),))
        new = secrets.token_hex(16)
        staging.initialize(conn, new)
        assert conn.execute("SELECT count(*) FROM m2_sessions").fetchone() == (0,)
        assert conn.execute("SELECT coverage FROM m2_cases WHERE case_id='demo-1'").fetchone() == ("demo change",)
        assert all(verify_password(h, new) for h, in conn.execute("SELECT password_hash FROM m2_users WHERE NOT demo_created"))
        assert conn.execute("SELECT enabled FROM m2_users WHERE demo_created").fetchone() == (False,)
