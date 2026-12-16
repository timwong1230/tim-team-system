"""Single Render Web Service: Next.js on $PORT, FastAPI on loopback."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_API_PORT = 8020


def api_port() -> int:
    raw = os.getenv("M2_API_PORT", "").strip()
    if not raw:
        return DEFAULT_API_PORT
    port = int(raw)
    if not (1 <= port <= 65535):
        raise RuntimeError("M2_API_PORT must be between 1 and 65535")
    return port


def configure():
    if os.getenv("M2_STAGING_DATABASE_URL") or os.getenv("M2_STAGING_PASSWORD"):
        raise RuntimeError("Production must not use staging credentials")
    if os.getenv("M2_LOCAL_HTTP"):
        raise RuntimeError("Production requires secure cookies; unset M2_LOCAL_HTTP")
    url = os.getenv("M2_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("Set M2_DATABASE_URL to the dedicated production database")
    name = conninfo_to_dict(url).get("dbname")
    if name in {None, "", "m2_staging", "m2demo", "m2test", "postgres"}:
        raise RuntimeError("Use a dedicated production database name")
    if (ROOT / "web" / ".next" / "BUILD_ID").is_file() is False:
        raise RuntimeError("Build the Next.js app before starting production")
    # Same-origin rewrites in next.config.mjs bake M2_API_ORIGIN at build time.
    # Default loopback matches Render; local rehearsal may override M2_API_PORT.
    os.environ.setdefault("M2_API_ORIGIN", f"http://127.0.0.1:{api_port()}")


def wait_ready(url, process, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError("API process exited before becoming ready")
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if 200 <= response.status < 300:
                    return
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.4)
    raise RuntimeError("API health check timed out")


def main():
    configure()
    port = int(os.environ.get("PORT", "3000"))
    loopback = api_port()
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "m2_api.app:app",
         "--host", "127.0.0.1", "--port", str(loopback), "--access-log"],
        cwd=ROOT,
    )
    web = None

    def stop(*_args):
        for proc in (web, api):
            if proc and proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
        for proc in (web, api):
            if proc:
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        wait_ready(f"http://127.0.0.1:{loopback}/healthz", api)
        web = subprocess.Popen(
            ["npm", "--prefix", "web", "run", "start", "--", "-H", "0.0.0.0", "-p", str(port)],
            cwd=ROOT,
        )
        codes = set()
        while True:
            for proc in (api, web):
                code = proc.poll()
                if code is not None:
                    codes.add(code)
                    stop()
                    raise SystemExit(code or 1)
            time.sleep(1)
    finally:
        stop()


if __name__ == "__main__":
    main()
