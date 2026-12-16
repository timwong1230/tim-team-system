"""One-way migration from local Sheets CSVs and restricted reporting exports."""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import os
import re
import sys
from contextlib import ExitStack
from datetime import datetime, time
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from tt_core import passwords
from tt_core.constants import (
    GUEST_ROLE, GUEST_USERNAMES, INACTIVE_MEMBERS, IRIS_YTD_MONTH_KEY,
    MDRT_PROGRESS_MONTH_KEY, RECRUIT_ACTIVITY_TYPES, SALES_ACTIVITY_TYPES,
    SHEET_SCHEMAS, TRACK_RECRUIT, TRACK_SALES,
)

HK = ZoneInfo("Asia/Hong_Kong")
TRACKS = {"sales": TRACK_SALES, "recruit": TRACK_RECRUIT}
ACTIVITY_TRACKS = {**dict.fromkeys(SALES_ACTIVITY_TYPES, TRACK_SALES),
                   **dict.fromkeys(RECRUIT_ACTIVITY_TYPES, TRACK_RECRUIT)}
REQUIRED = {
    "users": {"username", "password", "role"},
    "prospects": {"username", "id", "name", "list_type"},
    "activities": {"username", "id", "date", "type", "points"},
    "followups": {"username", "id", "track", "person", "status"},
    "monthly_fyc": {"username", "month", "amount"},
}
OPTIONAL = {
    "quarterly_offers": {"id", "quarter", "kind", "title"},
    "common_forms": {"id", "title", "filename", "drive_file_id"},
    "iris_agent_map": {"username", "iris_code"},
    "coach_knowledge": {"doc_id", "title", "part", "pages", "text", "uploaded_by", "uploaded_at"},
    "system_settings": {"key", "value", "updated_at"},
}
KEYS = {
    "m2_users": ("username",), "m2_cases": ("owner", "case_id"),
    "m2_events": ("owner", "id"), "m2_fyc": ("owner", "month"),
    "m2_coach_documents": ("id",), "m2_quarterly_offers": ("id",),
    "m2_common_forms": ("id",), "m2_report_agents": ("username",), "m2_team_sc": ("year",),
}
EMPTY_ONLY = (
    "m2_sessions", "m2_operations", "m2_admin_events", "m2_telegram_pending",
    "m2_telegram_links", "m2_telegram_attempts", "m2_forms_folder", "m2_report_previews",
    "m2_report_log", "m2_news",
)


class TransferError(Exception):
    """Only fixed messages and source positions may be shown to the operator."""


def require(condition, message):
    if not condition:
        raise TransferError(message)


def timestamp(value):
    if not value:
        return None
    # Sheets can display unpadded year-first or Hong Kong day-first dates.
    match = re.fullmatch(r"(\d{1,4})([-/])(\d{1,2})\2(\d{1,4})(?:[ T](.+))?", value)
    require(match, "invalid date or timestamp")
    a, sep, month, b, clock = match.groups()
    if len(a) == 4 and len(b) <= 2:
        year, day = a, b
    elif sep == "/" and len(b) == 4 and len(a) <= 2:
        year, day = b, a
    else:
        raise TransferError("invalid date format")
    try:
        dt = datetime(int(year), int(month), int(day))
        if clock:
            if re.fullmatch(r"\d{1,2}:\d\d(?::\d\d)? [AP]M", clock, re.I):
                fmt = "%I:%M:%S %p" if clock.count(":") == 2 else "%I:%M %p"
                t = datetime.strptime(clock.upper(), fmt).time()
            else:
                require(re.fullmatch(r"\d{1,2}:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:[0-5]\d)?",
                                     clock), "invalid time")
                hour, rest = clock.replace("Z", "+00:00").split(":", 1)
                t = time.fromisoformat(f"{hour.zfill(2)}:{rest}")
            dt = datetime.combine(dt, t)
        return dt.astimezone(HK) if dt.tzinfo else dt.replace(tzinfo=HK)
    except (ValueError, OverflowError):
        raise TransferError("invalid date or timestamp") from None


def day(value):
    return timestamp(value).date() if value else None


def number(value, *, integer=False):
    require(re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", value),
            "invalid number")
    amount = Decimal(value.replace(",", ""))
    if integer:
        require(0 <= amount <= 2147483647 and amount == int(amount), "invalid count")
        return int(amount)
    require(abs(amount) < 10**14 and amount == round(amount, 2), "invalid money amount")
    return amount


def credentials(cell, flag):
    stored = passwords.normalize_cell(cell)
    require(stored, "missing password")
    flag = flag.lower()
    require(flag in {"", "0", "0.0", "false", "no", "n", "1", "1.0", "true", "yes", "y"},
            "invalid must_change")
    change = flag in {"1", "1.0", "true", "yes", "y"}
    if not passwords.is_hashed(stored):
        return passwords.hash_password(stored), change or passwords.is_default_plaintext(stored)
    try:
        _, iterations, salt, digest = stored.split("$")
        require(iterations.isdecimal() and 0 < int(iterations) <= 2_000_000
                and len(base64.b64decode(salt, validate=True)) == 16
                and len(base64.b64decode(digest, validate=True)) == 32,
                "invalid password hash")
    except ValueError:
        raise TransferError("invalid password hash") from None
    return stored, change or any(passwords.verify_password(stored, p)
                                 for p in passwords.DEFAULT_PASSWORDS)


def read_sheet(directory, sheet, consume):
    try:
        with (directory / f"{sheet}.csv").open(encoding="utf-8-sig", newline="") as src:
            reader = csv.reader(src, strict=True)
            headers = [h.strip() for h in next(reader, [])]
            require(len(headers) == len(set(headers))
                    and (REQUIRED | OPTIONAL)[sheet] <= set(headers) <= set(SHEET_SCHEMAS[sheet]),
                    "missing, unknown or duplicate columns")
            for cells in reader:
                if not any(v.strip() for v in cells):
                    continue
                require(len(cells) == len(headers) and not any("\0" in v for v in cells),
                        "invalid CSV row")
                row = dict.fromkeys(SHEET_SCHEMAS[sheet], "")
                row.update((k, v if k in {"note", "factfind", "coverage", "text"} else v.strip())
                           for k, v in zip(headers, cells))
                consume(row)
    except TransferError as exc:
        raise TransferError(f"{sheet}.csv:{reader.line_num}: {exc}") from None
    except (OSError, UnicodeError, csv.Error, ValueError):
        raise TransferError(f"{sheet}.csv: cannot read CSV or invalid value") from None


class Snapshot:
    """Validate the entire input before opening a database connection."""

    def __init__(self, directory):
        self.users = {}
        self.logins = set()
        self.cases = {}
        self.prospect_keys = set()
        self.current = {}
        self.ties = set()
        self.events = {}
        self.activities = {}
        self.fyc = {}
        self.extra = {}
        self.today = datetime.now(HK).date()
        read_sheet(directory, "users", self.read_users)
        require(self.users, "users.csv: no accounts")
        self.read_owned(directory, "prospects", self.read_prospects)
        self.read_owned(directory, "activities", self.read_activities)
        self.read_owned(directory, "followups", self.read_followups)
        require(not self.ties, "followups.csv: ambiguous latest reminder")
        self.read_owned(directory, "monthly_fyc", self.read_monthly_fyc)
        for sheet in OPTIONAL:
            if (directory / f"{sheet}.csv").exists():
                read_sheet(directory, sheet, getattr(self, "read_" + sheet))
        self.finish_documents()
        for key, (event, customer_id) in self.activities.items():
            if event["case_id"]:
                case = self.cases.get((event["owner"], event["case_id"]))
                require(case and case["customer_id"] == customer_id,
                        "activities.csv: missing or conflicting case")
                require(ACTIVITY_TRACKS.get(event["outcome"], case["track"]) == case["track"],
                        "activities.csv: conflicting track")
            self.events[key] = event

    def read_owned(self, directory, sheet, consume):
        from tt_core.cache_store import normalize_id

        seen = set()

        def checked(row):
            owner = row["username"]
            require(owner in self.users and self.users[owner]["role"] != GUEST_ROLE,
                    "unknown or guest owner")
            if sheet != "monthly_fyc" or row["id"]:
                row["id"] = normalize_id(row["id"])
                key = owner, row["id"]
                require(row["id"] and key not in seen, "missing or duplicate ID")
                seen.add(key)
            if "case_id" in row:
                require(bool(row["case_id"]) == bool(row["customer_id"]),
                        "partial customer/case link")
            consume(row)

        read_sheet(directory, sheet, checked)

    def read_users(self, row):
        owner, role = row["username"], row["role"]
        login = owner.casefold()
        require(login and login not in self.logins, "missing or duplicate username")
        self.logins.add(login)
        require(role in {"Leader", "Member", GUEST_ROLE}, "invalid role")
        if login in {u.casefold() for u in GUEST_USERNAMES}:
            role = GUEST_ROLE
        active = login not in {u.casefold() for u in INACTIVE_MEMBERS} and role != GUEST_ROLE
        hashed, change = credentials(row["password"], row["must_change"])
        self.users[owner] = dict(username=owner, role=role, password_hash=hashed,
                                 must_change=change, active=active,
                                 avatar=row["avatar"], team=row["team"], last_read=row["last_read"],
                                 recruit=number(row["recruit"] or "0", integer=True))

    def case(self, row, sheet, name, track):
        from tt_core.customers import identity

        owner = row["username"]
        customer, case_id = identity(row, sheet)
        key = owner, case_id
        require(name and track in TRACKS.values(), "missing name or invalid track")
        case = self.cases.setdefault(key, dict(
            owner=owner, customer_id=customer, case_id=case_id, track=track, name=name,
            status="open", stage="", next_date=None, next_action="", updated_at=None,
            factfind="", coverage="", selling_products="", proposal_url="", fyc=0,
            year=None, quarter=None, recruit_category="",
        ))
        require(case["customer_id"] == customer and case["track"] == track,
                "conflicting customer or track")
        return key, case

    def read_prospects(self, row):
        key, case = self.case(row, "prospects", row["name"], TRACKS.get(row["list_type"]))
        require(key not in self.prospect_keys, "multiple prospects for one case")
        self.prospect_keys.add(key)
        created = timestamp(row["created_at"])
        if row["year"]:
            case["year"] = number(row["year"], integer=True)
            require(1 <= case["year"] <= 9999, "invalid year")
        if row["quarter"]:
            case["quarter"] = number(row["quarter"], integer=True)
            require(1 <= case["quarter"] <= 4, "invalid quarter")
        case["recruit_category"] = row["recruit_category"]
        url = row["proposal_url"]
        if url:
            parts = urlsplit(url)
            require(url.startswith("https://") and parts.hostname and parts.port != 0
                    and not re.search(r"[\s\\\x00-\x1f]", url), "invalid proposal URL")
        case.update(fyc=number(row["fyc"] or "0"), updated_at=timestamp(row["updated_at"]) or created,
                    factfind=row["factfind"], coverage=row["coverage"],
                    proposal_url=row["proposal_url"], selling_products=row["selling_products"])

    def read_activities(self, row):
        date = day(row["date"])
        require(date and date <= self.today and row["type"], "invalid activity date or type")
        event = dict(owner=row["username"], id=row["id"], case_id=row["case_id"] or None,
                     act_date=date, outcome=row["type"], points=number(row["points"], integer=True),
                     stage="", next_action="", next_date=None, note=row["note"],
                     created_at=timestamp(row["timestamp"]) or datetime.combine(date, time(), HK))
        self.activities[row["username"], row["id"]] = event, row["customer_id"]

    def read_followups(self, row):
        from tt_core.cache_store import normalize_id

        key, case = self.case(row, "followups", row["person"], row["track"])
        owner, case_id = key
        status = row["status"].lower()
        require(status in {"open", "won", "done", "paused"}, "invalid status")
        date, due = day(row["act_date"]), day(row["next_date"])
        require(status != "open" or (due and row["next_action"]), "incomplete open reminder")
        created, updated = timestamp(row["created_at"]), timestamp(row["updated_at"])
        note = row["note"]
        outcome = row["outcome"] or row["act_type"]
        points = None
        event_id = row["id"]
        if row["activity_id"]:
            event_id = normalize_id(row["activity_id"])
            linked = self.activities.pop((owner, event_id), None)
            require(linked, "missing or already linked activity")
            act, customer = linked
            require(not customer or (act["case_id"], customer) == (case_id, case["customer_id"]),
                    "conflicting activity link")
            require(not date or act["act_date"] == date, "conflicting activity date")
            require(all(not v or v == act["outcome"] for v in (row["act_type"], row["outcome"])),
                    "conflicting activity type")
            date, points = act["act_date"], act["points"]
            created = created or act["created_at"]
            outcome = outcome or act["outcome"]
            if act["note"] and act["note"] != note:
                note = f"{note}\n\n{act['note']}" if note else act["note"]
        elif (owner, event_id) in self.activities or (owner, event_id) in self.events:
            # Legacy sheets had independent numeric counters. Equal IDs aren't a link.
            event_id = f"followup:{event_id}"
        require((owner, event_id) not in self.events and (owner, event_id) not in self.activities,
                "event ID conflict")
        require(date or created or updated, "missing event date")
        require(not (date and due and due < date), "next date precedes activity")
        if not date:
            created = created or updated
            date = created.date()
        require(date <= self.today, "future event")
        require(ACTIVITY_TRACKS.get(outcome, case["track"]) == case["track"],
                "conflicting activity track")
        created = created or datetime.combine(date, time(), HK)
        fields = dict(stage=row["stage"], next_action=row["next_action"], next_date=due)
        self.events[owner, event_id] = dict(
            owner=owner, id=event_id, case_id=case_id, act_date=date, outcome=outcome or status,
            points=points, note=note, created_at=created, **fields,
        )
        # Match the legacy case index: outstanding reminder first, then most recent.
        rank = status == "open", updated or created, created
        previous = self.current.get(key)
        require(not previous or not (previous[0] and rank[0]), "multiple open reminders")
        if rank == previous:
            self.ties.add(key)
        if previous is None or rank > previous:
            self.ties.discard(key)
            self.current[key] = rank
            if key not in self.prospect_keys:
                case["name"] = row["person"]
            case.update(status=status, updated_at=rank[1], **fields)

    def read_monthly_fyc(self, row):
        owner, month = row["username"], row["month"]
        if month not in {IRIS_YTD_MONTH_KEY, MDRT_PROGRESS_MONTH_KEY}:
            require(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month) and month[:4] != "0000",
                    "invalid month")
        require((owner, month) not in self.fyc, "duplicate owner/month")
        self.fyc[owner, month] = dict(owner=owner, month=month, amount=number(row["amount"]),
                                      source=row["source"], updated_at=timestamp(row["updated_at"]))

    def add(self, table, key, **fields):
        rows = self.extra.setdefault(table, {})
        require(key and key not in rows, "missing or duplicate identifier")
        rows[key] = fields

    def read_quarterly_offers(self, row):
        require(row["quarter"] in {"Q1", "Q2", "Q3", "Q4"} and
                row["kind"] in {"customer", "agent"} and row["title"], "invalid offer")
        row.update(sort=number(row["sort"] or "0", integer=True), updated_at=timestamp(row["updated_at"]))
        self.add("m2_quarterly_offers", row["id"], **row)

    def read_common_forms(self, row):
        drive_id = row["drive_file_id"]
        require(row["title"] and row["filename"] and re.fullmatch(r"[a-zA-Z0-9_-]+", drive_id),
                "invalid Drive form")
        require(all(r["drive_file_id"] != drive_id for r in self.extra.get("m2_common_forms", {}).values()),
                "duplicate Drive form")
        row.update(size_bytes=number(row["size_bytes"] or "0", integer=True),
                   uploaded_at=timestamp(row["uploaded_at"]), category=row["category"] or "其他",
                   mime=row["mime"] or "application/octet-stream")
        self.add("m2_common_forms", row["id"], **row)

    def read_iris_agent_map(self, row):
        user, code = row["username"], row["iris_code"].upper()
        require(self.users.get(user, {}).get("role") == "Member" and re.fullmatch("[A-Z0-9_-]{1,40}", code),
                "invalid member or agent code")
        require(all(r["code"] != code for r in self.extra.get("m2_report_agents", {}).values()),
                "duplicate agent code")
        self.add("m2_report_agents", user, username=user, code=code)

    def read_system_settings(self, row):
        # Never carry over arbitrary settings, bot links or service credentials.
        require(row["key"] == "team_sc", "export only the team_sc row")
        updated = timestamp(row["updated_at"])
        amount = number(row["value"].removeprefix("HK$").removeprefix("$").strip())
        require(updated and amount >= 0, "invalid Team SC or missing date")
        self.add("m2_team_sc", updated.year, year=updated.year, amount=amount)

    def read_coach_knowledge(self, row):
        key = uuid5(NAMESPACE_URL, "m2:knowledge:" + row["doc_id"])
        part = number(row["part"], integer=True)
        metadata = dict(id=key, title=row["title"], pages=number(row["pages"], integer=True),
                        uploaded_by=row["uploaded_by"], uploaded_at=timestamp(row["uploaded_at"]))
        require(row["doc_id"] and 0 < len(row["title"]) <= 120 and metadata["pages"]
                and metadata["uploaded_by"] in self.users and metadata["uploaded_at"]
                and part and row["text"].strip(), "invalid document part")
        doc = self.extra.setdefault("m2_coach_documents", {}).setdefault(key, dict(parts={}, **metadata))
        require(part not in doc["parts"] and all(doc[k] == v for k, v in metadata.items()),
                "duplicate or conflicting document part")
        doc["parts"][part] = row["text"]

    def finish_documents(self):
        digests = set()
        total = 0
        for doc in self.extra.get("m2_coach_documents", {}).values():
            parts = doc.pop("parts")
            require(max(parts) == len(parts), "coach_knowledge.csv: missing part")
            text = "\n\n".join(parts[i] for i in sorted(parts))
            digest = hashlib.sha256(text.encode()).hexdigest()
            total += len(text)
            require(50 <= len(text) <= 250000 and total <= 1000000 and digest not in digests,
                    "coach_knowledge.csv: duplicate or invalid document size")
            digests.add(digest)
            doc.update(body=text, digest=digest)

    def tables(self):
        return {"m2_users": self.users, "m2_cases": self.cases,
                "m2_events": self.events, "m2_fyc": self.fyc, **self.extra}


def connect():
    import psycopg

    url = os.getenv("M2_DATABASE_URL", "").strip()
    require(url, "set M2_DATABASE_URL")
    require(not os.getenv("M2_STAGING_DATABASE_URL"), "transfer not available in staging")
    conn = psycopg.connect(url)
    if conn.info.dbname == "m2_staging":
        conn.close()
        raise TransferError("transfer not available in staging")
    return conn


def apply(snapshot):
    with connect() as conn:
        insert_snapshot(conn, snapshot)


def insert_snapshot(conn, snapshot):
    """Use the caller's transaction, including for atomic staging setup."""
    from psycopg import sql

    tables = snapshot.tables()
    names = [*KEYS, *EMPTY_ONLY]
    with conn.cursor() as cur:
        # Fail closed if a policy could hide existing rows from the importer.
        cur.execute("SET LOCAL row_security = off")
        cur.execute(sql.SQL("LOCK TABLE {} IN EXCLUSIVE MODE NOWAIT").format(
            sql.SQL(", ").join(map(sql.Identifier, names))))
        for name in names:
            cur.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(name)))
            require(cur.fetchone() is None, "target not empty; import refused")
        for name, rows in tables.items():
            if not rows:
                continue
            columns = next(iter(rows.values())).keys()
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(name), sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(map(sql.Placeholder, columns)))
            cur.executemany(query, rows.values())
            require(cur.rowcount == len(rows), "unexpected inserted row count")
    reconcile(conn, snapshot, check_hash=True)


def reconcile(conn, snapshot, *, check_hash=False):
    """Check each owner's projected records, not just team totals.

    During import compare the actual hashes. A separate run may have generated
    fresh salts from plaintext cells, so never compare those new hashes later.
    Do not put a key, name or value in validation errors.
    """
    from psycopg import sql

    tables = snapshot.tables()
    for table, keys in KEYS.items():
        expected = tables.get(table, {})
        sample = next(iter(expected.values()), {})
        columns = [k for k in sample if check_hash or k != "password_hash"] or keys
        query = sql.SQL("SELECT {} FROM {}").format(
            sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(table))
        seen = 0
        for record in conn.execute(query):
            seen += 1
            row = dict(zip(columns, record))
            parts = tuple(row[k] for k in keys)
            source = expected.get(parts[0] if len(parts) == 1 else parts)
            require(source and all(row[k] == source[k] for k in columns),
                    f"{table}: data mismatch; do not cut over")
        require(seen == len(expected), f"{table}: count mismatch; do not cut over")


# Explicit reporting projection: no credentials, private notes or client details.
REPORTS = {
    "users": "SELECT username, role, active, recruit FROM m2_users ORDER BY username",
    "cases": """SELECT owner, case_id, customer_id, track, stage, status, fyc, next_date, updated_at
                FROM m2_cases ORDER BY owner, case_id""",
    "events": """SELECT owner, id, case_id, act_date, outcome, points, stage, next_date, created_at
                 FROM m2_events ORDER BY owner, id""",
    "monthly_fyc": "SELECT owner AS username, month, amount FROM m2_fyc ORDER BY owner, month",
}


def report_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(directory):
    counts = {}
    with ExitStack() as cleanup, connect() as conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cur.execute("SET LOCAL TIME ZONE 'Asia/Hong_Kong'")
        cur.execute("SET LOCAL row_security = off")
        directory.mkdir(mode=0o700)
        cleanup.callback(directory.rmdir)
        for name, query in REPORTS.items():
            cur.execute(query)
            path = directory / f"{name}.csv"
            with path.open("x", encoding="utf-8-sig", newline="") as out:
                cleanup.callback(path.unlink)
                writer = csv.writer(out)
                writer.writerow([field.name for field in cur.description])
                writer.writerows(map(report_cell, row) for row in cur)
            counts[name] = cur.rowcount
        cleanup.pop_all()
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("import", allow_abbrev=False)
    load.add_argument("directory", type=Path)
    load.add_argument("--apply", action="store_true", help="write to an initialized empty database")
    commands.add_parser("verify").add_argument("directory", type=Path)
    commands.add_parser("export").add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command in ("import", "verify"):
            snapshot = Snapshot(args.directory)
            if args.command == "verify":
                with connect() as conn:
                    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    conn.execute("SET LOCAL row_security = off")
                    reconcile(conn, snapshot)
                action = "verified"
            elif args.apply:
                apply(snapshot)
                action = "applied"
            else:
                action = "dry run"
            counts = {k: len(v) for k, v in snapshot.tables().items()}
        else:
            counts = export(args.directory)
            action = "exported"
    except TransferError as exc:
        print(f"Transfer failed: {exc}", file=sys.stderr)
        return 1
    except FileExistsError:
        print("Transfer failed: export requires a new directory", file=sys.stderr)
        return 1
    except Exception:
        # Driver errors can contain SQL parameters, whole rows and the DSN.
        print("Transfer failed: check dependencies, database/schema, locks and file access",
              file=sys.stderr)
        return 1
    print(action, *(f"{k}={v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
