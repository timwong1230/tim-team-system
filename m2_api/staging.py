"""Single-process, synthetic-only deployment of the exported UI and real API."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
import uvicorn
from fastapi.staticfiles import StaticFiles
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from tt_core import passwords
from . import db, demo, transfer

EXPORT = Path(__file__).resolve().parents[1] / "web" / "out"


def configure():
    if os.getenv("M2_DATABASE_URL") or os.getenv("M2_LOCAL_HTTP"):
        raise RuntimeError("Staging requires its own database and secure cookies")
    url = os.environ["M2_STAGING_DATABASE_URL"]
    if conninfo_to_dict(url).get("dbname") != "m2_staging":
        raise RuntimeError("Expected the dedicated m2_staging database")
    password = os.environ.pop("M2_STAGING_PASSWORD")
    if not 16 <= len(password.strip()) <= 128 or password.strip() != password:
        raise RuntimeError("Use a separate 16–128 character staging password")
    dsn = make_conninfo(url, options="-csearch_path=m2_sandbox")
    with psycopg.connect(dsn, connect_timeout=10) as conn:
        if conn.info.dbname != "m2_staging":
            raise RuntimeError("Unexpected database")
        initialize(conn, password)
    os.environ["M2_DATABASE_URL"] = dsn


def initialize(conn, password):
    """Seed exactly once. A restart never resets test records or scores."""
    conn.execute("SELECT pg_advisory_xact_lock(23041761)")
    if not conn.execute("SELECT to_regnamespace('m2_sandbox')").fetchone()[0]:
        conn.execute("CREATE SCHEMA m2_sandbox")
        conn.execute("SET LOCAL search_path = m2_sandbox")
        db.install(conn)
        with TemporaryDirectory() as folder:
            demo.generate(Path(folder), password)
            transfer.insert_snapshot(conn, transfer.Snapshot(Path(folder)))
        conn.execute("CREATE TABLE m2_demo_seed_v1 (created_at timestamptz NOT NULL)")
        conn.execute("INSERT INTO m2_demo_seed_v1 VALUES (now())")
        return

    if not conn.execute("SELECT 1 FROM m2_sandbox.m2_demo_seed_v1").fetchone():
        raise RuntimeError("Not an initialized sandbox")
    conn.execute("SET LOCAL search_path = m2_sandbox")
    db.install(conn)
    rows = conn.execute("SELECT username, password_hash FROM m2_sandbox.m2_users WHERE NOT demo_created").fetchall()
    if {row[0] for row in rows} != {"Tim", "Mia", "Ken", "Manager"}:
        raise RuntimeError("Unexpected staging accounts")
    if any(not passwords.verify_password(stored, password) for _, stored in rows):
        for username, _ in rows:
            conn.execute("""UPDATE m2_sandbox.m2_users SET password_hash=%s, failed_attempts=0
                            WHERE username=%s""", (passwords.hash_password(password), username))
        # A rotated sandbox password also ends access for extra test accounts.
        conn.execute("UPDATE m2_sandbox.m2_users SET active=false WHERE demo_created")
        conn.execute("DELETE FROM m2_sandbox.m2_sessions")


def create_app():
    if "M+2 · 測試版" not in (EXPORT / "index.html").read_text(encoding="utf-8"):
        raise RuntimeError("Build web with NEXT_PUBLIC_M2_STAGING=1 first")
    configure()
    from .app import app

    @app.get("/healthz")
    def ready():
        with db.connection() as conn:
            conn.execute("SELECT 1 FROM m2_demo_seed_v1")
        return {"status": "ok"}

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if request.url.path.startswith("/_next/static/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    # Mount last so the application, never the static directory, handles /api.
    app.mount("/", StaticFiles(directory=EXPORT, html=True))
    return app


if __name__ == "__main__":
    uvicorn.run(create_app(), host="0.0.0.0" if os.getenv("RENDER") else "127.0.0.1",
                port=int(os.getenv("PORT", "8022")), access_log=False)
