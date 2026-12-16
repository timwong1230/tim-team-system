"""PostgreSQL only: never fall back to the live Streamlit cache or Sheets."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = Path(__file__).with_name("schema.sql")
_pool: ConnectionPool | None = None


def dsn():
    url = os.getenv("M2_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("Set M2_DATABASE_URL to a dedicated M+2 PostgreSQL database")
    return url


@asynccontextmanager
async def lifespan(app):
    global _pool
    with ConnectionPool(dsn(), kwargs={"row_factory": dict_row, "connect_timeout": 5},
                        min_size=1, max_size=10, timeout=5) as pool:
        with pool.connection() as db:
            db.execute("SELECT username FROM m2_users LIMIT 0")
        _pool = pool
        try:
            yield
        finally:
            _pool = None


def connection():
    if _pool is None:
        raise RuntimeError("Database pool not running")
    return _pool.connection()


def install(conn):
    """Install the base schema before the additive feature DDL in one transaction."""
    conn.execute(SCHEMA.read_text(encoding="utf-8"))
    for feature in sorted(SCHEMA.parent.glob("*.sql")):
        if feature != SCHEMA:
            conn.execute(feature.read_text(encoding="utf-8"))


if __name__ == "__main__":
    with psycopg.connect(dsn()) as db:
        install(db)
