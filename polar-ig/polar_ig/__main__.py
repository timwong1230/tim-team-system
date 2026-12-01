"""Preview the calendar, or publish the piece that is due in this run's window.

  python -m polar_ig plan
  python -m polar_ig reply "where are you?"
  python -m polar_ig run-due

run-due looks back 45 minutes. A late rerun the next day does not republish
yesterday. It stays a dry-run until IG_USER_ID, IG_ACCESS_TOKEN, and
POLAR_PUBLIC_BASE_URL are set and POLAR_IG_DRY_RUN=0.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta

from . import brand
from .content import HK, pieces_between, preview
from .inbox import reply_to
from .publish import PublishError, publish_piece

WINDOW = timedelta(minutes=45)


def _plan(days: int) -> int:
    today = datetime.now(HK).date()
    rows = preview(today, days)
    json.dump(rows, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    print(f"# {len(rows)} pieces from {today.isoformat()}", file=sys.stderr)
    print(f"# bio ({len(brand.BIO)} chars)\n{brand.BIO}", file=sys.stderr)
    return 0


def _reply(text: str) -> int:
    print(json.dumps(reply_to(text), indent=2, ensure_ascii=False))
    return 0


def _run_due() -> int:
    now = datetime.now(HK)
    due = pieces_between(now - WINDOW, now)
    if not due:
        print(f"Nothing due in the last {int(WINDOW.total_seconds() // 60)} minutes ({now.isoformat()}).")
        return 0
    base = os.getenv("POLAR_PUBLIC_BASE_URL", "").strip().rstrip("/")
    for piece in due:
        image_url = f"{base}/ig/{piece.id}.jpg" if base else ""
        print(f"\n== {piece.id} {piece.kind} {piece.scheduled_at.isoformat()}")
        print(piece.caption)
        if not image_url:
            print("Skipped live publish: set POLAR_PUBLIC_BASE_URL to an https host for the card.")
            continue
        try:
            result = publish_piece(piece, image_url=image_url)
        except PublishError as exc:
            print(f"Publish failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps({k: v for k, v in result.items() if k != "caption"}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "plan"
    if cmd == "plan":
        days = int(argv[1]) if len(argv) > 1 else 14
        return _plan(days)
    if cmd == "reply":
        return _reply(" ".join(argv[1:]))
    if cmd == "run-due":
        return _run_due()
    print("Use: plan [days] | reply <message> | run-due", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
