"""Send AI Tim Telegram reminders. Run by .github/workflows/telegram-reminders.yml.

Usage: python scripts/send_telegram_reminders.py daily|weekly [--dry-run]

Needs GSPREAD_KEY (Google service-account JSON). The bot token comes from
TELEGRAM_BOT_TOKEN, or else the token a Leader saved in the app.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["daily", "weekly"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not os.environ.get("GSPREAD_KEY", "").strip():
        print("GSPREAD_KEY not set — skipping reminders (add it under repo Settings → Secrets).")
        return 0

    from tt_core import telegram_reminders as tr

    if not tr.bot_token():
        print("No Telegram bot token (TELEGRAM_BOT_TOKEN or app setting) — skipping.")
        return 0

    res = tr.run(args.kind, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 1 if res["errors"] and not res["sent"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
