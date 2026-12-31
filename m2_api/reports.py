"""Leader-only IRIS imports. Never call the Streamlit/Sheets sync functions."""

import base64
import csv
import io
import os
import re
import zipfile
from datetime import datetime
from decimal import Decimal
from itertools import islice
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictBool

from tt_core.constants import (
    IRIS_AGENT_ALIASES, IRIS_CODE_ALIASES, IRIS_MONTH_ALIASES,
    IRIS_MONTHLY_COMPLETION_ALIASES, MDRT_CREDIT_ALIASES, MDRT_PROGRESS_MONTH_KEY,
    is_roster_hidden,
)
from tt_core.iris import normalize_month

from . import drive
from .auth import current_user
from .db import connection
from .transfer import HK, TransferError, number

router = APIRouter(prefix="/reports")
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 30_000
MONTH = r"^20\d\d-(?:0[1-9]|1[0-2])$"
FOLDERS = {"daily": "M2_IRIS_DRIVE_FOLDER_ID", "mdrt": "M2_MDRT_DRIVE_FOLDER_ID"}
STALE = "預覽已過期，或資料已更改。請重新預覽。"


def leader(user=Depends(current_user)):
    if user["role"] != "Leader":
        raise HTTPException(403, "只限主管同步業績報告。")
    return user["username"]


Leader = Annotated[str, Depends(leader)]


class Preview(BaseModel, extra="forbid"):
    kind: Literal["daily", "mdrt"]
    month: str | None = Field(default=None, pattern=MONTH)
    source: Literal["upload", "drive"] = "upload"
    filename: str = Field(default="", max_length=255)
    content: str = Field(default="", max_length=4 * ((MAX_BYTES + 2) // 3))


class Confirmation(BaseModel, extra="forbid"):
    token: UUID
    confirm: StrictBool


class Agent(BaseModel, extra="forbid"):
    username: str = Field(min_length=1, max_length=128, pattern=r"^[^\x00]+$")
    code: str = Field(pattern=r"^[a-zA-Z0-9_-]{0,40}$")


def folder(kind):
    if os.getenv("M2_STAGING_DATABASE_URL") or not drive.configured():
        return None
    value = os.getenv(FOLDERS[kind], "").strip()
    return value if re.fullmatch(r"[\w-]+", value, re.ASCII) else None


def latest(kind):
    """Only read the configured inbox. No caller-supplied Drive IDs or URLs."""
    inbox = folder(kind)
    if not inbox:
        raise HTTPException(409, "未啟用 Drive 匯入，請上傳報告。")
    try:
        from googleapiclient.http import MediaIoBaseDownload

        files = drive.service().files()
        result = files.list(
            q=f"'{inbox}' in parents and trashed=false", orderBy="modifiedTime desc",
            fields="files(id,name,size)", pageSize=100,
            supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()
        suffixes = (".xlsx", ".csv", ".pdf") if kind == "mdrt" else (".xlsx", ".csv")
        entry = next((f for f in result["files"] if f["name"].lower().endswith(suffixes)
                      and not f["name"].startswith("~$")), None)
        if not entry:
            raise HTTPException(404, "Drive 資料夾內未有合適嘅報告。")
        if not 0 < int(entry.get("size", 0)) <= MAX_BYTES:
            raise HTTPException(422, "請使用非空白、8 MB 以內嘅報告。")
        buf = io.BytesIO()
        media = files.get_media(fileId=entry["id"], supportsAllDrives=True)
        download = MediaIoBaseDownload(buf, media, chunksize=1024 * 1024)
        done = False
        while not done:
            _, done = download.next_chunk()
            if buf.tell() > MAX_BYTES:
                raise HTTPException(422, "檔案超過 8 MB 上限。")
        return entry["name"], buf.getvalue()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "未能讀取 Drive。請檢查資料夾及讀取權限。") from None


def compact(value):
    return re.sub(r"[\s_-]+", "", str(value)).lower()


def column(header, aliases):
    # Exact aliases only. The legacy substring fallback also accepts YTD and generic FYC.
    for alias in aliases:
        key = compact(alias)
        if key in header:
            if header.count(key) > 1:
                raise HTTPException(422, "報告有重複欄位，請核對標題。")
            return header.index(key)
    return None


def table(rows, kind):
    """Locate headers below export titles. Keep identifiers as text, including leading zeroes."""
    for raw in islice(rows, 10):
        header = [compact(cell) for cell in raw]
        code = column(header, IRIS_CODE_ALIASES)
        name = column(header, IRIS_AGENT_ALIASES)
        if code is None and name is None:
            continue
        aliases = ([a for a in MDRT_CREDIT_ALIASES if "credit" in a and "mdrt" in a]
                   if kind == "mdrt" else
                   ["MTD_Comp_FYC", "MTD Completion FYC", "Monthly Completion FYC",
                    *IRIS_MONTHLY_COMPLETION_ALIASES])
        amount = column(header, aliases)
        if amount is None:
            continue
        month = column(header, IRIS_MONTH_ALIASES) if kind == "daily" else None
        for row in rows:
            if not row or all(c is None or c == "" for c in row):
                continue
            if len(row) > len(header) and any(row[len(header):]):
                raise HTTPException(422, "報告行列未對齊，請核對 CSV 分隔符號。")

            def cell(index):
                if index is None or index >= len(row) or row[index] is None:
                    return ""
                return str(row[index]).strip()

            yield cell(code), cell(name), cell(amount), cell(month)
        return


def spreadsheet(raw, kind):
    from openpyxl import load_workbook

    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 64 * 1024 * 1024:
            raise HTTPException(422, "Excel 解壓後太大，請另存為 CSV。")
    book = load_workbook(io.BytesIO(raw), data_only=True, read_only=True, keep_links=False)
    try:
        for sheet in book:
            if sheet.sheet_state != "visible":
                continue
            if (sheet.max_column or 0) > 512 or (sheet.max_row or 0) > MAX_ROWS + 10:
                raise HTTPException(422, "Excel 行列太多，請保留所需欄位再上傳。")
            rows = table(sheet.values, kind)
            first = next(rows, None)
            if first:
                yield first
                yield from rows
                return
    finally:
        book.close()


def pdf_rows(raw):
    """Text-based MDRT Progress exports, not arbitrary PDFs with numbers in them."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted or len(reader.pages) > 100:
        raise HTTPException(422, "請用無加密、100 頁以內嘅 MDRT PDF。")
    # Do not assume the last number on an arbitrary line is eligible credit.
    heading = False
    columns = None
    for page in reader.pages:
        text = page.extract_text(extraction_mode="layout") or ""
        if "totalcrediteligibleformdrt" in compact(text):
            heading = True
            columns = None
        if not heading:
            continue
        for line in text.splitlines():
            # Positioned PDF cells are separated by layout whitespace. Only
            # trust the index when all cells are present, including other totals.
            cells = re.split(r"\s{2,}", line.strip())
            header = [compact(cell) for cell in cells]
            if "totalcrediteligibleformdrt" in header:
                code = column(header, IRIS_CODE_ALIASES)
                name = column(header, IRIS_AGENT_ALIASES)
                amount = column(header, ["Total Credit eligible for MDRT"])
                if code is not None or name is not None:
                    columns = len(header), code, name, amount
                continue
            if columns:
                width, code, name, amount = columns
                if len(cells) == width:
                    yield (cells[code] if code is not None else "",
                           cells[name] if name is not None else "", cells[amount], "")
                continue
            line = " ".join(line.split())
            if len(line) > 512:
                continue
            match = re.fullmatch(
                r"([^\d]*)\b(\d{4,6}) ([^\d$]*?)((?:HK\$|\$)? ?[+-]?\d[\d,.]*)",
                line,
            )
            if match:
                before, code, after, value = match.groups()
                yield code, (before or after).strip(), value, ""


def parse(raw, filename, kind):
    if not 0 < len(raw) <= MAX_BYTES:
        raise HTTPException(422, "請使用非空白、8 MB 以內嘅報告。")
    filename = filename.lower()
    try:
        if filename.endswith(".csv"):
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp950")
            rows = table(csv.reader(io.StringIO(text), strict=True), kind)
        elif filename.endswith(".xlsx"):
            rows = spreadsheet(raw, kind)
        elif filename.endswith(".pdf") and kind == "mdrt":
            rows = pdf_rows(raw)
        else:
            raise HTTPException(422, "請上傳 XLSX 或 CSV。MDRT 亦支援文字版 PDF。")
        result = list(islice(rows, MAX_ROWS + 1))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "未能讀取檔案，請檢查格式或另存為 CSV。") from None
    if len(result) > MAX_ROWS:
        raise HTTPException(422, "報告超過 30,000 行，請分拆後再試。")
    if not result:
        detail = ("請核對顧問欄及 MTD_Comp_FYC，唔接受 Submission 或 YTD。"
                  if kind == "daily" else
                  "請核對顧問欄及 Total Credit eligible for MDRT。掃描或欄位未對齊嘅 PDF 請改用 CSV。")
        raise HTTPException(422, detail)
    return result


def members(db):
    rows = db.execute("""
        SELECT username, code FROM m2_users LEFT JOIN m2_report_agents USING (username)
        WHERE active AND role='Member' ORDER BY username
    """).fetchall()
    return [row for row in rows if not is_roster_hidden(row["username"])]


@router.get("")
def settings(user: Leader):
    with connection() as db:
        history = db.execute("""
            SELECT id, synced_at, leader, kind, source, periods, updated
            FROM m2_report_log ORDER BY id DESC LIMIT 10
        """).fetchall()
        return dict(members=members(db), history=history, month=datetime.now(HK).strftime("%Y-%m"),
                    drive={kind: bool(folder(kind)) for kind in FOLDERS})


@router.put("/agent")
def map_agent(body: Agent, user: Leader):
    with connection() as db:
        if not db.execute("""SELECT 1 FROM m2_users WHERE username=%s AND active
                             AND role='Member' FOR SHARE""", (body.username,)).fetchone():
            raise HTTPException(422, "請選擇在職團隊成員。")
        if not body.code:
            db.execute("DELETE FROM m2_report_agents WHERE username=%s", (body.username,))
        else:
            try:
                db.execute("""INSERT INTO m2_report_agents(username,code) VALUES (%s,%s)
                              ON CONFLICT (username) DO UPDATE SET code=excluded.code""",
                           (body.username, body.code.upper()))
            except UniqueViolation:
                raise HTTPException(409, "呢個 IRIS 編號已對應另一位成員。") from None
        return members(db)


def period(value, fallback):
    if not value:
        return fallback
    if re.fullmatch(r"20\d\d[-/]\d{1,2}[-/]\d{1,2}(?: 00:00:00)?", value):
        return datetime.strptime(value.split()[0].replace("/", "-"), "%Y-%m-%d").strftime("%Y-%m")
    if re.fullmatch(r"20\d\d(?:[-/]\d{1,2}|\d\d)", value):
        normalized = normalize_month(value, "")
        if re.fullmatch(MONTH, normalized):
            return normalized
    return None


def plan(rows, roster, body):
    names = {m["username"].lower(): m for m in roster}
    codes = {m["code"]: m for m in roster if m["code"]}
    matched = {}
    unmatched = invalid = 0
    for code, name, value, raw_month in rows:
        if not code and re.fullmatch(r"\d{4,}", name):
            code, name = name, ""
        by_name = names.get(name.lower())
        member = codes.get(code.upper()) if code else by_name
        if not member or (by_name and member != by_name):
            unmatched += 1
            continue
        try:
            amount = number(re.sub(r"^(?:HK\$|\$)\s*", "", value, flags=re.I))
            month = MDRT_PROGRESS_MONTH_KEY if body.kind == "mdrt" else period(raw_month, body.month)
        except (TransferError, ValueError, ArithmeticError):
            invalid += 1
            continue
        if not month or (body.kind == "mdrt" and amount < 0):
            invalid += 1
            continue
        key = member["username"], month
        if key in matched and Decimal(matched[key]["amount"]) != amount:
            raise HTTPException(422, "同一成員同一期有不同金額，請核對後重新上傳。")
        matched[key] = dict(**member, month=month, amount=f"{amount:.2f}")
    return matched, unmatched, invalid


@router.post("/preview")
def preview(body: Preview, user: Leader):
    if body.source == "drive":
        filename, raw = latest(body.kind)
    else:
        filename = body.filename
        try:
            raw = base64.b64decode(body.content, validate=True)
        except ValueError:
            raise HTTPException(422, "上傳資料不完整，請重新選擇檔案。") from None
    rows = parse(raw, filename, body.kind)
    with connection() as db:
        changes, unmatched, invalid = plan(rows, members(db), body)
        current = db.execute("""SELECT owner,month,amount FROM m2_fyc
                                WHERE owner=ANY(%s) AND month=ANY(%s)""",
                             (list({u for u, _ in changes}), list({m for _, m in changes}))).fetchall()
        previous = {(r["owner"], r["month"]): str(r["amount"]) for r in current}
        for key, item in changes.items():
            item["previous"] = previous.get(key)
        items = [changes[key] for key in sorted(changes)]
        db.execute("DELETE FROM m2_report_previews WHERE expires_at<=now() OR leader=%s", (user,))
        token = uuid4() if items else None
        if token:
            db.execute("""INSERT INTO m2_report_previews (leader,token,expires_at,kind,source,changes)
                          VALUES (%s,%s,now()+interval '15 minutes',%s,%s,%s)
                          ON CONFLICT (leader) DO UPDATE SET token=excluded.token,
                          expires_at=excluded.expires_at,kind=excluded.kind,
                          source=excluded.source,changes=excluded.changes""",
                       (user, token, body.kind, body.source, Jsonb(items)))
        return dict(token=token, filename=filename, changes=items, unmatched=unmatched, invalid=invalid)


@router.post("/confirm")
def confirm(body: Confirmation, user: Leader):
    if not body.confirm:
        raise HTTPException(422, "請先核對並確認同步。")
    with connection() as db:
        saved = db.execute("""DELETE FROM m2_report_previews WHERE leader=%s AND token=%s
                              AND expires_at>now() RETURNING kind,source,changes""",
                           (user, body.token)).fetchone()
        if not saved:
            raise HTTPException(409, STALE)
        # Pin account roles and mappings and compare the previewed balances in
        # the writes themselves. A single stale row rolls back the entire sync.
        db.execute("LOCK TABLE m2_report_agents IN SHARE MODE")
        owners = sorted({r["username"] for r in saved["changes"]} | {user})
        people = db.execute("""
            SELECT username, role, code FROM m2_users u LEFT JOIN m2_report_agents USING (username)
            WHERE active AND username=ANY(%s)
            ORDER BY username COLLATE "C" FOR SHARE OF u
        """, (owners,)).fetchall()
        if not any(p["username"] == user and p["role"] == "Leader" for p in people):
            raise HTTPException(403, "只限主管同步業績報告。")
        roster = {p["username"]: p["code"] for p in people if p["role"] == "Member"}
        source = f'{saved["kind"]}:{saved["source"]}'
        for row in saved["changes"]:
            owner = row["username"]
            if owner not in roster or roster[owner] != row["code"]:
                raise HTTPException(409, STALE)
            if row["previous"] is None:
                write = db.execute("""INSERT INTO m2_fyc(owner,month,amount,source,updated_at)
                                      VALUES (%s,%s,%s,%s,now()) ON CONFLICT DO NOTHING""",
                                   (owner, row["month"], row["amount"], source))
            else:
                write = db.execute("""UPDATE m2_fyc SET amount=%s,source=%s,updated_at=now()
                                      WHERE owner=%s AND month=%s AND amount=%s""",
                                   (row["amount"], source, owner, row["month"], row["previous"]))
            if write.rowcount != 1:
                raise HTTPException(409, STALE)
        periods = sorted({r["month"] for r in saved["changes"]})
        return db.execute("""
            INSERT INTO m2_report_log (leader,kind,source,periods,updated) VALUES (%s,%s,%s,%s,%s)
            RETURNING id,synced_at,leader,kind,source,periods,updated
        """, (user, saved["kind"], saved["source"], periods, len(saved["changes"]))).fetchone()
