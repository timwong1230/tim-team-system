from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from .paths import DB_PATH, MENU_PATH
from .seats import SEATS


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    migrations = [
        ("tables", "zone", "TEXT"),
        ("tables", "sort_order", "INTEGER NOT NULL DEFAULT 0"),
        ("menu_items", "image", "TEXT"),
        ("sessions", "guest_name", "TEXT"),
        ("sessions", "discount_percent", "REAL NOT NULL DEFAULT 0"),
        ("sessions", "subtotal", "REAL"),
        ("sessions", "snack_charge", "REAL"),
        ("sessions", "service_charge", "REAL"),
        ("sessions", "discount_amount", "REAL"),
        ("sessions", "total", "REAL"),
        ("sessions", "receipt_path", "TEXT"),
        ("sessions", "business_date", "TEXT"),
        ("sessions", "payment_method", "TEXT"),
        ("sessions", "snack_waived", "INTEGER NOT NULL DEFAULT 0"),
        ("sessions", "ff_party", "INTEGER NOT NULL DEFAULT 0"),
        ("sessions", "ff_expected", "INTEGER NOT NULL DEFAULT 0"),
        ("sessions", "ff_default_price", "REAL"),
        # Bill audit: first open stays on opened_at; reopen-edit stamps these.
        ("sessions", "edit_count", "INTEGER NOT NULL DEFAULT 0"),
        ("sessions", "last_edited_at", "TEXT"),
        ("sessions", "first_closed_at", "TEXT"),
        ("orders", "created_by", "TEXT"),
        ("orders", "deliver_table_id", "INTEGER"),
        ("orders", "gift_message", "TEXT"),
    ]
    for table, col, decl in migrations:
        if not _column_exists(conn, table, col):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_date TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ff_party_guests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            guest_label TEXT NOT NULL,
            head_price REAL NOT NULL,
            package_label TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            paid_at TEXT,
            order_id INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY(session_id) REFERENCES sessions(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            method TEXT NOT NULL,
            amount REAL NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(session_id) REFERENCES sessions(id)
        )
        """
    )
    conn.commit()


def init_db() -> None:
    conn = connect()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS tables (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS menu_categories (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            sort_order INTEGER NOT NULL,
            promo TEXT NOT NULL DEFAULT 'none'
        );

        CREATE TABLE IF NOT EXISTS menu_items (
            id TEXT PRIMARY KEY,
            category_id TEXT NOT NULL,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            unit TEXT,
            note TEXT,
            allow_note INTEGER NOT NULL DEFAULT 0,
            available INTEGER NOT NULL DEFAULT 1,
            image TEXT,
            FOREIGN KEY(category_id) REFERENCES menu_categories(id)
        );

        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_id INTEGER NOT NULL,
            party_size INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'open',
            opened_at TEXT NOT NULL,
            closed_at TEXT,
            discount_percent REAL NOT NULL DEFAULT 0,
            subtotal REAL,
            snack_charge REAL,
            service_charge REAL,
            discount_amount REAL,
            total REAL,
            receipt_path TEXT,
            business_date TEXT,
            payment_method TEXT,
            FOREIGN KEY(table_id) REFERENCES tables(id)
        );

        CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_date TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS session_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            method TEXT NOT NULL,
            amount REAL NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(session_id) REFERENCES sessions(id)
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            table_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'new',
            note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(session_id) REFERENCES sessions(id),
            FOREIGN KEY(table_id) REFERENCES tables(id)
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            item_id TEXT NOT NULL,
            item_name TEXT NOT NULL,
            category_id TEXT NOT NULL,
            promo TEXT NOT NULL DEFAULT 'none',
            qty INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            line_total REAL NOT NULL,
            note TEXT,
            FOREIGN KEY(order_id) REFERENCES orders(id)
        );

        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guest_name TEXT NOT NULL,
            party_size INTEGER NOT NULL DEFAULT 2,
            booking_date TEXT NOT NULL,
            booking_time TEXT NOT NULL,
            note TEXT,
            status TEXT NOT NULL DEFAULT 'confirmed',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS daily_cash_tilt (
            business_date TEXT PRIMARY KEY,
            amount REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS daily_report_snapshots (
            business_date TEXT PRIMARY KEY,
            gross_sales REAL NOT NULL DEFAULT 0,
            session_count INTEGER NOT NULL DEFAULT 0,
            claims_total REAL NOT NULL DEFAULT 0,
            cash_tilt REAL NOT NULL DEFAULT 0,
            by_payment_method_json TEXT NOT NULL DEFAULT '[]',
            sessions_json TEXT NOT NULL DEFAULT '[]',
            claims_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        );

        -- Separate from menu_items.available, which sync_menu resets on every boot.
        CREATE TABLE IF NOT EXISTS sold_out_items (
            item_id TEXT PRIMARY KEY,
            since TEXT NOT NULL
        );
        """
    )
    conn.commit()
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_bookings_date
        ON bookings (booking_date, booking_time)
        """
    )
    conn.commit()
    _ensure_columns(conn)
    _rewrite_chinese_promo_notes(conn)
    _seed_tables(conn)
    sync_menu(conn)
    conn.close()


def _rewrite_chinese_promo_notes(conn: sqlite3.Connection) -> None:
    """Replace legacy Chinese discount tags baked into order line notes."""
    replacements = (
        ("[7折]", "[30% OFF]"),
        ("[8折]", "[20% OFF]"),
    )
    for old, new in replacements:
        conn.execute(
            "UPDATE order_items SET note = REPLACE(note, ?, ?) WHERE note LIKE ?",
            (old, new, f"%{old}%"),
        )
    conn.commit()


def _seat_id(seat: dict) -> int:
    zone = seat["zone"]
    code = (seat.get("code") or "").upper()
    if zone == "boss":
        # BOSSJON / BOSSBARRY / BOSSTIM / BOSSZIV → 31-34
        from .seats import BOSSES

        for i, b in enumerate(BOSSES):
            if code == f"BOSS{b['id'].upper()}":
                return 31 + i
        return 39
    if zone == "table_split":
        # TABLE1A–TABLE5D → 41–60 (clear of boss 31–39)
        from .seats import parse_table_split

        parsed = parse_table_split(code)
        if not parsed:
            return 60
        num, letter = parsed
        return 40 + (num - 1) * 4 + (ord(letter) - ord("A")) + 1
    num = int("".join(ch for ch in code if ch.isdigit()) or "0")
    if zone == "table":
        return num  # 1-5
    if zone == "bar":
        return 10 + num  # 11-16
    if zone == "demo":
        return 30  # DEMO practice seat
    return 20 + num  # 21-29 terrace


def _seed_tables(conn: sqlite3.Connection) -> None:
    """Sync Polar seat map; deactivate seats no longer used."""
    conn.execute("UPDATE tables SET active = 0")
    wanted_codes = {s["code"] for s in SEATS}
    # Free codes that will be claimed by new seat ids (avoid UNIQUE conflicts)
    for seat in SEATS:
        sid = _seat_id(seat)
        conn.execute(
            "UPDATE tables SET code = 'OLD_' || id || '_' || code WHERE code = ? AND id != ?",
            (seat["code"], sid),
        )
    for seat in SEATS:
        sid = _seat_id(seat)
        conn.execute(
            """
            INSERT INTO tables (id, code, label, zone, sort_order, active)
            VALUES (?, ?, ?, ?, ?, 1)
            ON CONFLICT(id) DO UPDATE SET
              code=excluded.code,
              label=excluded.label,
              zone=excluded.zone,
              sort_order=excluded.sort_order,
              active=1
            """,
            (sid, seat["code"], seat["label"], seat["zone"], seat["sort"]),
        )
    # Keep any leftover historical rows inactive
    conn.execute(
        f"UPDATE tables SET active = 0 WHERE code NOT IN ({','.join('?' for _ in wanted_codes)})",
        tuple(wanted_codes),
    )
    conn.commit()


def sync_menu(conn: sqlite3.Connection) -> None:
    """Upsert categories/items from menu.json (prices, notes, images)."""
    menu = json.loads(MENU_PATH.read_text(encoding="utf-8"))
    keep_cats: list[str] = []
    keep_items: list[str] = []
    for cat in menu["categories"]:
        keep_cats.append(cat["id"])
        conn.execute(
            "INSERT OR REPLACE INTO menu_categories (id, name, sort_order, promo) VALUES (?, ?, ?, ?)",
            (cat["id"], cat["name"], cat["sort"], cat.get("promo", "none")),
        )
        for item in cat["items"]:
            keep_items.append(item["id"])
            conn.execute(
                """
                INSERT INTO menu_items
                (id, category_id, name, price, unit, note, allow_note, available, image)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(id) DO UPDATE SET
                  category_id=excluded.category_id,
                  name=excluded.name,
                  price=excluded.price,
                  unit=excluded.unit,
                  note=excluded.note,
                  allow_note=excluded.allow_note,
                  image=excluded.image,
                  available=1
                """,
                (
                    item["id"],
                    cat["id"],
                    item["name"],
                    float(item["price"]),
                    item.get("unit"),
                    item.get("note"),
                    1 if item.get("allow_note") else 0,
                    item.get("image"),
                ),
            )
    # Drop retired categories (e.g. old "wine") so guest tabs stay clean.
    if keep_cats:
        placeholders = ",".join("?" * len(keep_cats))
        conn.execute(
            f"DELETE FROM menu_categories WHERE id NOT IN ({placeholders})",
            keep_cats,
        )
    if keep_items:
        placeholders = ",".join("?" * len(keep_items))
        conn.execute(
            f"UPDATE menu_items SET available = 0 WHERE id NOT IN ({placeholders})",
            keep_items,
        )
    conn.commit()


def load_menu_meta() -> dict[str, Any]:
    return json.loads(MENU_PATH.read_text(encoding="utf-8"))


def get_table_by_code(conn: sqlite3.Connection, code: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM tables WHERE UPPER(code) = ? AND active = 1",
        (code.upper(),),
    ).fetchone()


def list_active_tables(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM tables WHERE active = 1 ORDER BY sort_order ASC, id ASC"
    ).fetchall()


def list_guest_tables(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Printed guest QR seats only (no boss/demo/table splits)."""
    return conn.execute(
        """
        SELECT * FROM tables
        WHERE active = 1
          AND COALESCE(zone, '') NOT IN ('boss', 'demo', 'table_split')
        ORDER BY sort_order ASC, id ASC
        """
    ).fetchall()


def list_table_splits(conn: sqlite3.Connection, parent_code: str) -> list[sqlite3.Row]:
    """Staff-only split seats for a physical table (TABLE1 → 1A/1B/…)."""
    parent = (parent_code or "").upper()
    if parent not in {f"TABLE{i}" for i in range(1, 6)}:
        return []
    return conn.execute(
        """
        SELECT * FROM tables
        WHERE active = 1
          AND zone = 'table_split'
          AND code GLOB ?
        ORDER BY sort_order ASC, id ASC
        """,
        (f"{parent}[A-D]",),
    ).fetchall()


def find_next_open_split(
    conn: sqlite3.Connection, parent_code: str
) -> sqlite3.Row | None:
    """First split seat under parent with no open session (A → D)."""
    from .seats import next_split_letter, parse_table_split

    used_open: set[str] = set()
    empty_by_letter: dict[str, sqlite3.Row] = {}
    for split in list_table_splits(conn, parent_code):
        parsed = parse_table_split(split["code"])
        if not parsed:
            continue
        letter = parsed[1]
        if get_open_session(conn, split["id"]):
            used_open.add(letter)
        else:
            empty_by_letter[letter] = split
    wanted = next_split_letter(used_open)
    if not wanted:
        return None
    return empty_by_letter.get(wanted)


def get_open_session(conn: sqlite3.Connection, table_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM sessions WHERE table_id = ? AND status = 'open' ORDER BY id DESC LIMIT 1",
        (table_id,),
    ).fetchone()


def get_latest_closed_session(
    conn: sqlite3.Connection, table_id: int
) -> sqlite3.Row | None:
    """Most recently closed session on this seat (e.g. last boss Credit)."""
    return conn.execute(
        """
        SELECT * FROM sessions
        WHERE table_id = ? AND status = 'closed' AND closed_at IS NOT NULL
        ORDER BY closed_at DESC, id DESC
        LIMIT 1
        """,
        (table_id,),
    ).fetchone()


def transfer_open_session(
    conn: sqlite3.Connection,
    from_table_id: int,
    to_table_id: int,
) -> sqlite3.Row:
    """Move an open session and all its orders to another guest table."""
    if from_table_id == to_table_id:
        raise ValueError("Source and target table are the same")
    source = get_open_session(conn, from_table_id)
    if not source:
        raise ValueError("No open session on source table")
    if get_open_session(conn, to_table_id):
        raise ValueError("Target table already has an open session")
    conn.execute(
        "UPDATE sessions SET table_id = ? WHERE id = ?",
        (to_table_id, source["id"]),
    )
    conn.execute(
        "UPDATE orders SET table_id = ? WHERE session_id = ?",
        (to_table_id, source["id"]),
    )
    conn.commit()
    moved = get_open_session(conn, to_table_id)
    if not moved:
        raise RuntimeError("Transfer failed")
    return moved


def start_session(
    conn: sqlite3.Connection,
    table_id: int,
    guest_name: str,
    party_size: int = 1,
) -> sqlite3.Row:
    """Create or refresh open session with guest name + party size."""
    name = (guest_name or "").strip()
    if not name:
        raise ValueError("Guest name required")
    size = max(1, int(party_size or 1))
    session = get_open_session(conn, table_id)
    if session:
        conn.execute(
            "UPDATE sessions SET guest_name = ?, party_size = ? WHERE id = ?",
            (name, size, session["id"]),
        )
        conn.commit()
        return get_open_session(conn, table_id)
    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO sessions (table_id, party_size, guest_name, status, opened_at)
        VALUES (?, ?, ?, 'open', ?)
        """,
        (table_id, size, name, now),
    )
    conn.commit()
    return conn.execute("SELECT * FROM sessions WHERE id = ?", (cur.lastrowid,)).fetchone()


def ensure_session(
    conn: sqlite3.Connection,
    table_id: int,
    party_size: int = 1,
    guest_name: str | None = None,
) -> sqlite3.Row:
    session = get_open_session(conn, table_id)
    if session:
        updates = []
        params: list[Any] = []
        if party_size and party_size != session["party_size"]:
            updates.append("party_size = ?")
            params.append(party_size)
        if guest_name and guest_name.strip() and guest_name.strip() != (session["guest_name"] or ""):
            updates.append("guest_name = ?")
            params.append(guest_name.strip())
        if updates:
            params.append(session["id"])
            conn.execute(
                f"UPDATE sessions SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            conn.commit()
            session = get_open_session(conn, table_id)
        return session
    if not guest_name or not guest_name.strip():
        raise ValueError("Guest name required to open session")
    return start_session(conn, table_id, guest_name, party_size)


def publish_event(conn: sqlite3.Connection, kind: str, payload: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO events (kind, payload, created_at) VALUES (?, ?, ?)",
        (kind, json.dumps(payload), utc_now()),
    )
    conn.commit()


def get_session(conn: sqlite3.Connection, session_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()


def clear_open_session(conn: sqlite3.Connection, table_id: int) -> sqlite3.Row:
    """Void an open session (wrong-table / accidental open). Not a sale.

    Cancels all non-cancelled orders and marks the session ``voided`` so
    ``get_open_session`` and daily sales (``status='closed'``) ignore it.
    """
    session = get_open_session(conn, table_id)
    if not session:
        raise ValueError("No open session on this table")
    now = utc_now()
    conn.execute(
        """
        UPDATE orders
        SET status = 'cancelled', updated_at = ?
        WHERE session_id = ? AND status != 'cancelled'
        """,
        (now, session["id"]),
    )
    conn.execute("DELETE FROM ff_party_guests WHERE session_id = ?", (session["id"],))
    conn.execute("DELETE FROM session_payments WHERE session_id = ?", (session["id"],))
    conn.execute(
        """
        UPDATE sessions SET
          status = 'voided',
          closed_at = ?,
          discount_percent = 0,
          subtotal = 0,
          snack_charge = 0,
          service_charge = 0,
          discount_amount = 0,
          total = 0,
          receipt_path = NULL,
          business_date = NULL,
          payment_method = NULL,
          ff_party = 0,
          ff_expected = 0,
          ff_default_price = NULL
        WHERE id = ?
        """,
        (now, session["id"]),
    )
    conn.commit()
    cleared = get_session(conn, session["id"])
    if not cleared:
        raise ValueError("Session missing after clear")
    return cleared


def list_session_payments(
    conn: sqlite3.Connection, session_id: int
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, method, amount, sort_order
        FROM session_payments
        WHERE session_id = ?
        ORDER BY sort_order ASC, id ASC
        """,
        (int(session_id),),
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "method": str(r["method"] or ""),
            "amount": round(float(r["amount"] or 0), 1),
            "sort_order": int(r["sort_order"] or 0),
        }
        for r in rows
    ]


def update_session_payment_method(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    payment_id: int,
    method: str,
) -> dict[str, Any] | None:
    """Change one tender's method on a closed split bill. Amount stays the same."""
    row = conn.execute(
        """
        SELECT id, session_id, method, amount, sort_order
        FROM session_payments
        WHERE id = ? AND session_id = ?
        """,
        (int(payment_id), int(session_id)),
    ).fetchone()
    if not row:
        return None
    conn.execute(
        "UPDATE session_payments SET method = ? WHERE id = ? AND session_id = ?",
        (method, int(payment_id), int(session_id)),
    )
    return {
        "id": int(row["id"]),
        "method": method,
        "amount": round(float(row["amount"] or 0), 1),
        "sort_order": int(row["sort_order"] or 0),
    }


def replace_session_payments(
    conn: sqlite3.Connection,
    session_id: int,
    payments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Replace all tender rows for a session. ``payments`` = [{method, amount}, ...]."""
    conn.execute(
        "DELETE FROM session_payments WHERE session_id = ?", (int(session_id),)
    )
    cleaned: list[dict[str, Any]] = []
    for idx, raw in enumerate(payments):
        method = str((raw or {}).get("method") or "").strip()
        try:
            amount = round(float((raw or {}).get("amount") or 0), 1)
        except (TypeError, ValueError):
            amount = 0.0
        if not method or amount <= 0:
            continue
        conn.execute(
            """
            INSERT INTO session_payments (session_id, method, amount, sort_order)
            VALUES (?, ?, ?, ?)
            """,
            (int(session_id), method, amount, idx),
        )
        cleaned.append({"method": method, "amount": amount, "sort_order": idx})
    return cleaned


def format_payment_label(
    payment_method: str | None,
    payments: list[dict[str, Any]] | None = None,
) -> str:
    """Human label for receipts / reports (supports multi-tender)."""
    pays = [p for p in (payments or []) if float(p.get("amount") or 0) > 0]
    if len(pays) >= 2:
        parts = []
        for p in pays:
            amt = float(p["amount"])
            amt_s = f"{amt:.0f}" if amt == int(amt) else f"{amt:.1f}"
            parts.append(f"{p['method']} ${amt_s}")
        return " · ".join(parts)
    if len(pays) == 1:
        return str(pays[0]["method"])
    return str(payment_method or "").strip() or "—"


def session_is_ff_party(session: sqlite3.Row | None) -> bool:
    if not session:
        return False
    if "ff_party" not in session.keys():
        return False
    return bool(session["ff_party"])


def list_ff_party_guests(conn: sqlite3.Connection, session_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT * FROM ff_party_guests
        WHERE session_id = ?
        ORDER BY id ASC
        """,
        (session_id,),
    ).fetchall()


def get_ff_party_guest(conn: sqlite3.Connection, guest_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM ff_party_guests WHERE id = ?", (guest_id,)
    ).fetchone()


def add_ff_party_guest(
    conn: sqlite3.Connection,
    *,
    session_id: int,
    guest_label: str,
    head_price: float,
    package_label: str | None = None,
) -> sqlite3.Row:
    label = (guest_label or "").strip() or "Guest"
    price = round(float(head_price), 1)
    if price < 0:
        raise ValueError("Head price must be 0 or more")
    pkg = (package_label or "").strip() or None
    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO ff_party_guests
        (session_id, guest_label, head_price, package_label, status, created_at)
        VALUES (?, ?, ?, ?, 'pending', ?)
        """,
        (session_id, label[:40], price, pkg[:80] if pkg else None, now),
    )
    conn.commit()
    row = get_ff_party_guest(conn, int(cur.lastrowid))
    if not row:
        raise RuntimeError("Failed to add Free Flow guest")
    return row


def sync_ff_party_size(conn: sqlite3.Connection, session: sqlite3.Row) -> sqlite3.Row:
    """Party size = max(expected, guest list count), at least 1."""
    guests = list_ff_party_guests(conn, session["id"])
    expected = int(session["ff_expected"] or 0) if "ff_expected" in session.keys() else 0
    size = max(1, expected, len(guests))
    if size != session["party_size"]:
        conn.execute(
            "UPDATE sessions SET party_size = ? WHERE id = ?",
            (size, session["id"]),
        )
        conn.commit()
    refreshed = get_open_session(conn, session["table_id"]) or get_session(conn, session["id"])
    if not refreshed:
        raise RuntimeError("Session missing after party size sync")
    return refreshed


def mark_ff_party_guest_paid(
    conn: sqlite3.Connection,
    *,
    guest_id: int,
    order_id: int,
) -> sqlite3.Row:
    now = utc_now()
    conn.execute(
        """
        UPDATE ff_party_guests
        SET status = 'paid', paid_at = ?, order_id = ?
        WHERE id = ? AND status = 'pending'
        """,
        (now, order_id, guest_id),
    )
    conn.commit()
    row = get_ff_party_guest(conn, guest_id)
    if not row or row["status"] != "paid":
        raise ValueError("Guest already paid or missing")
    return row


def delete_ff_party_guest(conn: sqlite3.Connection, guest_id: int) -> None:
    row = get_ff_party_guest(conn, guest_id)
    if not row:
        raise ValueError("Guest not found")
    if row["status"] == "paid":
        raise ValueError("Cannot remove a paid Free Flow guest — void the bill line instead")
    conn.execute("DELETE FROM ff_party_guests WHERE id = ?", (guest_id,))
    conn.commit()


def ff_party_summary(conn: sqlite3.Connection, session_id: int) -> dict[str, Any]:
    guests = [dict(g) for g in list_ff_party_guests(conn, session_id)]
    paid = [g for g in guests if g.get("status") == "paid"]
    pending = [g for g in guests if g.get("status") != "paid"]
    return {
        "guests": guests,
        "paid_count": len(paid),
        "pending_count": len(pending),
        "paid_total": round(sum(float(g["head_price"]) for g in paid), 1),
        "pending_total": round(sum(float(g["head_price"]) for g in pending), 1),
    }


def add_claim(
    conn: sqlite3.Connection,
    *,
    business_date: str,
    category: str,
    amount: float,
) -> sqlite3.Row:
    cur = conn.execute(
        """
        INSERT INTO claims (business_date, category, amount, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (business_date, category, float(amount), utc_now()),
    )
    conn.commit()
    return conn.execute("SELECT * FROM claims WHERE id = ?", (cur.lastrowid,)).fetchone()


def list_claims(conn: sqlite3.Connection, business_date: str) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            """
            SELECT * FROM claims
            WHERE business_date = ?
            ORDER BY id ASC
            """,
            (business_date,),
        ).fetchall()
    )


def delete_claim(conn: sqlite3.Connection, claim_id: int) -> bool:
    cur = conn.execute("DELETE FROM claims WHERE id = ?", (claim_id,))
    conn.commit()
    return cur.rowcount > 0


def list_bookings_for_month(
    conn: sqlite3.Connection,
    year: int,
    month: int,
    *,
    include_cancelled: bool = False,
) -> list[sqlite3.Row]:
    prefix = f"{year:04d}-{month:02d}"
    if include_cancelled:
        return list(
            conn.execute(
                """
                SELECT * FROM bookings
                WHERE booking_date LIKE ?
                ORDER BY booking_date ASC, booking_time ASC, id ASC
                """,
                (f"{prefix}%",),
            ).fetchall()
        )
    return list(
        conn.execute(
            """
            SELECT * FROM bookings
            WHERE booking_date LIKE ?
              AND status != 'cancelled'
            ORDER BY booking_date ASC, booking_time ASC, id ASC
            """,
            (f"{prefix}%",),
        ).fetchall()
    )


def list_bookings_for_date(
    conn: sqlite3.Connection,
    booking_date: str,
    *,
    include_cancelled: bool = False,
) -> list[sqlite3.Row]:
    if include_cancelled:
        return list(
            conn.execute(
                """
                SELECT * FROM bookings
                WHERE booking_date = ?
                ORDER BY booking_time ASC, id ASC
                """,
                (booking_date,),
            ).fetchall()
        )
    return list(
        conn.execute(
            """
            SELECT * FROM bookings
            WHERE booking_date = ?
              AND status != 'cancelled'
            ORDER BY booking_time ASC, id ASC
            """,
            (booking_date,),
        ).fetchall()
    )


def get_booking(conn: sqlite3.Connection, booking_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()


def create_booking(
    conn: sqlite3.Connection,
    *,
    guest_name: str,
    party_size: int,
    booking_date: str,
    booking_time: str,
    note: str | None = None,
) -> sqlite3.Row:
    name = (guest_name or "").strip()
    if not name:
        raise ValueError("Guest name required")
    size = max(1, min(50, int(party_size or 1)))
    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO bookings (
            guest_name, party_size, booking_date, booking_time, note,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'confirmed', ?, ?)
        """,
        (name, size, booking_date, booking_time, (note or "").strip() or None, now, now),
    )
    conn.commit()
    row = get_booking(conn, int(cur.lastrowid))
    if not row:
        raise RuntimeError("Failed to create booking")
    return row


def update_booking(
    conn: sqlite3.Connection,
    booking_id: int,
    *,
    guest_name: str,
    party_size: int,
    booking_date: str,
    booking_time: str,
    note: str | None = None,
) -> sqlite3.Row:
    existing = get_booking(conn, booking_id)
    if not existing:
        raise ValueError("Booking not found")
    name = (guest_name or "").strip()
    if not name:
        raise ValueError("Guest name required")
    size = max(1, min(50, int(party_size or 1)))
    conn.execute(
        """
        UPDATE bookings SET
            guest_name = ?,
            party_size = ?,
            booking_date = ?,
            booking_time = ?,
            note = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            name,
            size,
            booking_date,
            booking_time,
            (note or "").strip() or None,
            utc_now(),
            booking_id,
        ),
    )
    conn.commit()
    row = get_booking(conn, booking_id)
    if not row:
        raise RuntimeError("Failed to update booking")
    return row


def get_cash_tilt(conn: sqlite3.Connection, business_date: str) -> float:
    row = conn.execute(
        "SELECT amount FROM daily_cash_tilt WHERE business_date = ?",
        (business_date,),
    ).fetchone()
    if not row:
        return 0.0
    return float(row["amount"] or 0)


def set_cash_tilt(conn: sqlite3.Connection, business_date: str, amount: float) -> float:
    value = max(0.0, float(amount or 0))
    conn.execute(
        """
        INSERT INTO daily_cash_tilt (business_date, amount, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(business_date) DO UPDATE SET
          amount = excluded.amount,
          updated_at = excluded.updated_at
        """,
        (business_date, value, utc_now()),
    )
    conn.commit()
    return value


def set_booking_status(
    conn: sqlite3.Connection,
    booking_id: int,
    status: str,
) -> sqlite3.Row:
    allowed = {"confirmed", "cancelled", "seated", "no_show"}
    if status not in allowed:
        raise ValueError("Invalid status")
    existing = get_booking(conn, booking_id)
    if not existing:
        raise ValueError("Booking not found")
    conn.execute(
        "UPDATE bookings SET status = ?, updated_at = ? WHERE id = ?",
        (status, utc_now(), booking_id),
    )
    conn.commit()
    row = get_booking(conn, booking_id)
    if not row:
        raise RuntimeError("Failed to update booking status")
    return row


def upsert_daily_report_snapshot(
    conn: sqlite3.Connection,
    *,
    business_date: str,
    gross_sales: float,
    session_count: int,
    claims_total: float,
    cash_tilt: float,
    by_payment_method: list[dict[str, Any]],
    sessions: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> None:
    """Persist a day's close figures so past reports survive session wipes."""
    conn.execute(
        """
        INSERT INTO daily_report_snapshots (
          business_date, gross_sales, session_count, claims_total, cash_tilt,
          by_payment_method_json, sessions_json, claims_json, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(business_date) DO UPDATE SET
          gross_sales = excluded.gross_sales,
          session_count = excluded.session_count,
          claims_total = excluded.claims_total,
          cash_tilt = excluded.cash_tilt,
          by_payment_method_json = excluded.by_payment_method_json,
          sessions_json = excluded.sessions_json,
          claims_json = excluded.claims_json,
          updated_at = excluded.updated_at
        """,
        (
            business_date,
            float(gross_sales or 0),
            int(session_count or 0),
            float(claims_total or 0),
            float(cash_tilt or 0),
            json.dumps(by_payment_method or [], ensure_ascii=False),
            json.dumps(sessions or [], ensure_ascii=False),
            json.dumps(claims or [], ensure_ascii=False),
            utc_now(),
        ),
    )
    conn.commit()


def get_daily_report_snapshot(
    conn: sqlite3.Connection, business_date: str
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM daily_report_snapshots WHERE business_date = ?",
        (business_date,),
    ).fetchone()
    if not row:
        return None
    try:
        by_pay = json.loads(row["by_payment_method_json"] or "[]")
    except json.JSONDecodeError:
        by_pay = []
    try:
        sessions = json.loads(row["sessions_json"] or "[]")
    except json.JSONDecodeError:
        sessions = []
    try:
        claims = json.loads(row["claims_json"] or "[]")
    except json.JSONDecodeError:
        claims = []
    return {
        "business_date": row["business_date"],
        "gross_sales": float(row["gross_sales"] or 0),
        "session_count": int(row["session_count"] or 0),
        "claims_total": float(row["claims_total"] or 0),
        "cash_tilt": float(row["cash_tilt"] or 0),
        "by_payment_method": by_pay if isinstance(by_pay, list) else [],
        "sessions": sessions if isinstance(sessions, list) else [],
        "claims": claims if isinstance(claims, list) else [],
        "updated_at": row["updated_at"],
    }


def count_daily_report_snapshots(conn: sqlite3.Connection) -> int:
    return int(
        conn.execute("SELECT COUNT(*) AS c FROM daily_report_snapshots").fetchone()["c"]
    )


def sold_out_item_ids(conn: sqlite3.Connection) -> set[str]:
    return {r["item_id"] for r in conn.execute("SELECT item_id FROM sold_out_items")}


def set_item_sold_out(conn: sqlite3.Connection, item_id: str, sold_out: bool) -> None:
    if sold_out:
        conn.execute(
            "INSERT OR IGNORE INTO sold_out_items (item_id, since) VALUES (?, ?)",
            (item_id, utc_now()),
        )
    else:
        conn.execute("DELETE FROM sold_out_items WHERE item_id = ?", (item_id,))
    conn.commit()


def reset_operational_data(conn: sqlite3.Connection) -> dict[str, int]:
    """Wipe live orders/sessions/events/claims/cash tilt.

    Keeps seats, menu, bookings, ``daily_report_snapshots``, and receipt PDFs
    so past Daily reports (totals + per-table bills) remain openable.
    """
    counts = {
        "order_items": conn.execute("SELECT COUNT(*) AS c FROM order_items").fetchone()["c"],
        "orders": conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"],
        "sessions": conn.execute("SELECT COUNT(*) AS c FROM sessions").fetchone()["c"],
        "events": conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"],
        "claims": conn.execute("SELECT COUNT(*) AS c FROM claims").fetchone()["c"],
        "daily_cash_tilt": conn.execute(
            "SELECT COUNT(*) AS c FROM daily_cash_tilt"
        ).fetchone()["c"],
        "daily_report_snapshots_kept": count_daily_report_snapshots(conn),
        "receipts_kept": True,
    }
    conn.execute("DELETE FROM order_items")
    conn.execute("DELETE FROM orders")
    conn.execute("DELETE FROM session_payments")
    conn.execute("DELETE FROM ff_party_guests")
    conn.execute("DELETE FROM sessions")
    conn.execute("DELETE FROM events")
    conn.execute("DELETE FROM claims")
    conn.execute("DELETE FROM daily_cash_tilt")
    conn.execute(
        "DELETE FROM sqlite_sequence WHERE name IN "
        "('order_items','orders','session_payments','ff_party_guests',"
        "'sessions','events','claims')"
    )
    conn.commit()
    return counts
