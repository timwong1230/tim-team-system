"""Authenticated team resources. PostgreSQL is the only writable catalogue."""

import base64
import hashlib
import json
import mimetypes
import os
import re
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import quote
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from tt_core import coach_knowledge, medical_uw as uw, offer_import, quarterly_offers as qo
from tt_core import client_pdf, recruit_compare as rc, whatsapp_share
from tt_core.proposal_offers import PRODUCT_OFFER_TOKENS

from . import drive
from .auth import current_user
from .db import connection

router = APIRouter(prefix="/resources", dependencies=[Depends(current_user)])
HK = ZoneInfo("Asia/Hong_Kong")
Quarter = Literal["Q1", "Q2", "Q3", "Q4"]
Kind = Literal["customer", "agent"]
MAX_FILE = 5 * 1024 * 1024
MAX_DRIVE = 20 * 1024 * 1024
PDF_LOCK = Lock()


def leader(user=Depends(current_user)):
    if user["role"] != "Leader":
        raise HTTPException(403, "只限 Leader 管理團隊資源。")
    return user


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    @field_validator("*")
    @classmethod
    def no_null_bytes(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("Invalid text")
        return value


def decode_file(value):
    try:
        data = base64.b64decode(value, validate=True)
    except ValueError:
        raise HTTPException(422, "檔案格式不正確。") from None
    if not 0 < len(data) <= MAX_FILE:
        raise HTTPException(422, "請選擇不超過 5 MB 嘅非空白檔案。")
    return data


def attachment(data, filename, mime="application/pdf"):
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
        "X-Content-Type-Options": "nosniff",
    })


def _catalog(db, quarter, kind):
    items = db.execute("""
        SELECT id,title,detail,note,sort,section FROM m2_quarterly_offers
        WHERE quarter=%s AND kind=%s ORDER BY sort,id
    """, (quarter, kind)).fetchall()
    version = hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()
    catalog = qo.catalog_from_flat_items(items, kind=kind)
    if not catalog["sections"]:
        return qo.default_catalog(quarter, kind), version, False
    if catalog["banner"] == "以下為 Leader 自訂項目（Google Sheet）":
        catalog["banner"] = ""
    return catalog, version, True


def get_quarterly_catalog(quarter, kind):
    """For other M+2 tools (e.g. proposal discounts), without loading Sheets."""
    with connection() as db:
        return _catalog(db, quarter, kind)[0]


def _editable(catalog):
    # Keep conditions and reward tiers when a Leader edits a built-in table.
    rows = []
    for section in catalog["sections"]:
        for product, *cells in section["rows"]:
            details = dict(zip(section["columns"][1:], cells))
            note = details.pop("備註", "")
            offer = (next(iter(details.values())) if len(details) == 1 else
                     "\n".join(f"{k}：{v}" for k, v in details.items() if v))
            rows.append(dict(product=product, section=section["title"], offer=offer, note=note))
    return rows


@router.get("/offers")
def offers(quarter: Quarter | None = None, kind: Kind = "customer", user=Depends(current_user)):
    current = qo.current_quarter_key(datetime.now(HK).date())
    quarter = quarter or current
    with connection() as db:
        catalog, version, custom = _catalog(db, quarter, kind)
    result = dict(quarters=qo.QUARTERS, current=current, quarter=quarter, kind=kind,
                  custom=custom, **catalog)
    if user["role"] == "Leader":
        result.update(version=version, rows=_editable(catalog),
                      tokens=sorted({t for values in PRODUCT_OFFER_TOKENS.values() for t in values}))
    return result


class OfferKey(Input):
    quarter: Quarter
    kind: Kind
    version: str = Field(pattern=r"^[a-f0-9]{64}$")


class Preview(OfferKey):
    data: str = Field(max_length=4 * ((MAX_FILE + 2) // 3))
    mode: Literal["merge", "replace"]


def _check_version(key, version):
    if key.version != version:
        raise HTTPException(409, "其他同事已更新呢份清單，請重新載入再編輯。")


@router.post("/offers/preview")
def preview(body: Preview, user=Depends(leader)):
    data = decode_file(body.data)
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "請選擇 PDF 檔案。")
    with PDF_LOCK:
        text, pages = coach_knowledge.extract_pdf_text(data)
    if len(text) < 50:
        raise HTTPException(422, "讀唔到足夠文字，請用有文字層嘅 PDF。")
    parsed = offer_import.parse(text, body.kind, use_ai=False)
    if not parsed["items"]:
        raise HTTPException(422, "未識別到優惠或獎賞，請核對類型或手動新增。")
    with connection() as db:
        catalog, version, _ = _catalog(db, body.quarter, body.kind)
    _check_version(body, version)
    rows = parsed["items"]
    if body.mode == "merge":
        rows = offer_import.merge(_editable(catalog), rows)
    return dict(rows=rows, banner=parsed["banner"] or catalog["banner"],
                footnote=parsed["footnote"] or catalog["footnote"],
                pages=pages, parsed=len(parsed["items"]))


class OfferRow(Input):
    section: str = Field(default="", max_length=200)
    product: str = Field(min_length=1, max_length=500)
    offer: str = Field(min_length=1, max_length=5000)
    note: str = Field(default="", max_length=2000)


class OfferEdit(OfferKey):
    banner: str = Field(default="", max_length=2000)
    footnote: str = Field(default="", max_length=2000)
    rows: list[OfferRow] = Field(max_length=500)
    reset: bool = False


@router.post("/offers")
def save_offers(body: OfferEdit, user=Depends(leader)):
    if body.reset == bool(body.rows) or any(r.product == offer_import.OVERVIEW_TITLE for r in body.rows):
        raise HTTPException(422, "請填寫項目，或選擇還原預設。推廣期請填喺總覽欄。")
    rows = [(r.product, r.offer, r.note, r.section) for r in body.rows]
    if not body.reset and (body.banner or body.footnote):
        rows.insert(0, (offer_import.OVERVIEW_TITLE, body.banner, body.footnote, ""))
    key = (body.quarter, body.kind)
    with connection() as db:
        # Serialize first saves too, when there are no existing rows to lock.
        db.execute("SELECT pg_advisory_xact_lock(23041762,hashtext(%s))", ("".join(key),))
        _check_version(body, _catalog(db, *key)[1])
        db.execute("DELETE FROM m2_quarterly_offers WHERE quarter=%s AND kind=%s", key)
        if rows:
            db.cursor().executemany("""
                INSERT INTO m2_quarterly_offers(id,quarter,kind,sort,title,detail,note,section)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, [(uuid4().hex, *key, i, *row) for i, row in enumerate(rows, 1)])
    return {"written": len(body.rows)}


@router.post("/offers/leaflet")
def leaflet():
    path = Path(__file__).parents[1] / "static/promos/crisis-allsupporter-100pct-q4-2026.pdf"
    return attachment(path.read_bytes(), path.name)


# The Streamlit common_forms module pulls in the legacy Sheets/cache stack.
# Keep the same categories and file types as m2_pages/common_forms.py.
CATEGORIES = ("簽單表格", "行政文件", "培訓工具", "招募工具", "產品資料", "Sales Kit", "其他")
EXTENSIONS = ".pdf .doc .docx .xls .xlsx .csv .png .jpg .jpeg .gif .webp .txt .zip".split()
NATIVE = {f"application/vnd.google-apps.{kind}" for kind in ("document", "spreadsheet", "presentation")}
EXAMPLES = {
    "example-sign": ("簽單表格", "簽單前核對清單", "核對身份及聯絡資料\n確認保障需要及預算\n核對簽署及日期"),
    "example-recruit": ("招募工具", "新人面談提綱", "工作目標\n入職及培訓安排\n津貼條件及合約風險\n下一步跟進"),
}


def staging():
    return bool(os.getenv("M2_STAGING_DATABASE_URL"))


def _example(key):
    category, title, text = EXAMPLES[key]
    content = f"測試範例 · {title}（非正式文件）\n\n{text}\n".encode()
    return dict(id=key, category=category, title=title, filename=title + ".txt",
                note="測試範例，非正式文件", size_bytes=len(content), uploaded_by="M+2",
                uploaded_at=None, example=True), content


def _folder(db):
    row = db.execute("SELECT folder_id FROM m2_forms_folder").fetchone()
    return row["folder_id"] if row else ""


@router.get("/forms")
def forms(user=Depends(current_user)):
    with connection() as db:
        rows = db.execute("""
            SELECT id,title,category,filename,size_bytes,uploaded_at,uploaded_by,note,drive_file_id,
                   mime FROM m2_common_forms ORDER BY uploaded_at DESC NULLS LAST,id
        """).fetchall()
        folder = _folder(db) if user["role"] == "Leader" and not staging() else ""
    for row in rows:
        file_id = row.pop("drive_file_id")
        if file_id and not staging():
            row["url"] = f"https://drive.google.com/open?id={quote(file_id)}"
        if row.pop("mime") in NATIVE:
            row["filename"] += ".pdf"
    if staging():
        rows.extend(_example(key)[0] for key in EXAMPLES)
    return dict(forms=rows, folder=folder, categories=CATEGORIES, extensions=EXTENSIONS,
                staging=staging(), connected=drive.configured())


class FormFields(Input):
    category: str = Field(max_length=80)
    note: str = Field(default="", max_length=500)


class Upload(FormFields):
    title: str = Field(default="", max_length=200)
    filename: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\\x00-\x1f]+$")
    data: str = Field(max_length=4 * ((MAX_FILE + 2) // 3))


@router.post("/forms")
def upload(body: Upload, user=Depends(leader)):
    name = Path(body.filename)
    if body.category not in CATEGORIES or name.suffix.lower() not in EXTENSIONS:
        raise HTTPException(422, "請核對分類及檔案格式。")
    content = decode_file(body.data)
    mime = mimetypes.guess_type(body.filename)[0] or "application/octet-stream"
    with connection() as db:
        db.execute("""
            INSERT INTO m2_common_forms(id,title,category,filename,mime,size_bytes,uploaded_by,note,content)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (uuid4().hex, body.title or name.stem, body.category, body.filename,
              mime, len(content), user["username"], body.note, content))
    return {"ok": True}


class FormId(Input):
    id: str = Field(min_length=1, max_length=255)


@router.post("/forms/remove")
def remove(body: FormId, user=Depends(leader)):
    with connection() as db:
        if not db.execute("DELETE FROM m2_common_forms WHERE id=%s", (body.id,)).rowcount:
            raise HTTPException(404, "搵唔到呢份文件。")
    return {"ok": True}


class Folder(Input):
    folder: str = Field(max_length=1000)


def _require_drive():
    if staging():
        raise HTTPException(403, "測試環境唔會連接 Google Drive。")


@router.post("/forms/folder")
def set_folder(body: Folder, user=Depends(leader)):
    _require_drive()
    folder = body.folder
    if folder:
        link = re.fullmatch(r"https://drive\.google\.com/drive/(?:u/\d+/)?folders/([\w-]+)/?(?:\?.*)?",
                            folder, re.ASCII)
        folder = link[1] if link else folder
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", folder):
            raise HTTPException(422, "請貼上 Google Drive 資料夾連結或 ID。")
    with connection() as db:
        if folder:
            db.execute("""INSERT INTO m2_forms_folder(folder_id) VALUES (%s)
                          ON CONFLICT (singleton) DO UPDATE SET folder_id=excluded.folder_id""", (folder,))
        else:
            db.execute("DELETE FROM m2_forms_folder")
    return {"folder": folder}


def _drive_files():
    _require_drive()
    return drive.service().files()


def _list_drive(folder):
    files = _drive_files()
    token = None
    entries = []
    while True:
        page = files.list(
            q=f"'{folder}' in parents and trashed=false and mimeType!='application/vnd.google-apps.folder'",
            fields="nextPageToken,files(id,name,size,mimeType,modifiedTime)", spaces="drive",
            pageToken=token, pageSize=100, supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()
        entries.extend(page.get("files", []))
        token = page.get("nextPageToken")
        if not token:
            return entries
        if len(entries) >= 1000:
            raise HTTPException(422, "資料夾太大，請分拆成每個最多 1,000 份文件。")


@router.post("/forms/sync")
def sync(body: FormFields, user=Depends(leader)):
    _require_drive()
    with connection() as db:
        folder = _folder(db)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", folder) or body.category not in CATEGORIES:
        raise HTTPException(422, "請先設定 Drive 資料夾及分類。")
    try:
        entries = _list_drive(folder)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "讀唔到 Drive，請核對資料夾及服務帳戶嘅檢視權限。") from None
    added = 0
    with connection() as db:
        if folder != _folder(db):
            raise HTTPException(409, "資料夾已更改，請重新同步。")
        for entry in entries:
            name = Path(entry["name"].replace("\\", "/")).name
            mime = entry["mimeType"]
            if mime not in NATIVE and (mime.startswith("application/vnd.google-apps.")
                                       or Path(name).suffix.lower() not in EXTENSIONS):
                continue
            added += db.execute("""
                INSERT INTO m2_common_forms
                (id,title,category,filename,mime,drive_file_id,size_bytes,uploaded_by,note,uploaded_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,coalesce(%s::timestamptz,now()))
                ON CONFLICT (drive_file_id) DO NOTHING
            """, (uuid4().hex, Path(name).stem, body.category, name, mime, entry["id"],
                  int(entry.get("size", 0)), user["username"], body.note, entry.get("modifiedTime"))).rowcount
    return dict(added=added, skipped=len(entries) - added)


@router.post("/forms/download")
def download(body: FormId):
    if staging() and body.id in EXAMPLES:
        row, content = _example(body.id)
    else:
        with connection() as db:
            row = db.execute("""
                SELECT filename,mime,drive_file_id,content FROM m2_common_forms WHERE id=%s
            """, (body.id,)).fetchone()
        if not row:
            raise HTTPException(404, "搵唔到呢份文件。")
        content = row["content"]
    if content is None:
        # Only resolve an id stored by the Leader's sync / reviewed migration.
        file_id = row["drive_file_id"]
        try:
            files = _drive_files()
            if row["mime"] in NATIVE:
                content = files.export_media(fileId=file_id, mimeType="application/pdf").execute()
                row["filename"] += ".pdf"
            else:
                meta = files.get(fileId=file_id, fields="size,trashed", supportsAllDrives=True).execute()
                if meta.get("trashed"):
                    raise HTTPException(404, "Drive 文件已移除。")
                if int(meta.get("size", 0)) > MAX_DRIVE:
                    raise HTTPException(413, "文件超過 20 MB，請用 Drive 開啟。")
                content = files.get_media(fileId=file_id, supportsAllDrives=True).execute()
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(502, "Drive 下載失敗，請聯絡 Leader 核對權限。") from None
    return attachment(content, row["filename"], "application/octet-stream")


@router.get("/underwriting")
def diseases():
    return dict(disclaimer=uw.disclaimer_text(), diseases=[
        {k: v for k, v in d.items() if k != "scenarios"} for d in uw.list_diseases()
    ])


class Answers(Input):
    disease: str = Field(max_length=100)
    answers: dict[str, str] = Field(max_length=50)
    client: str = Field(default="", max_length=100)


@router.post("/underwriting")
def underwriting(body: Answers):
    disease = uw.get_disease(body.disease)
    if not disease:
        raise HTTPException(404, "搵唔到相關疾病。")
    questions = disease["questions"]
    if len(body.answers) != len(questions) or any(
        body.answers.get(q["id"]) not in {o["value"] for o in q["options"]} for q in questions
    ):
        raise HTTPException(422, "請回答全部問題。")
    matches = uw.match_scenarios(disease, body.answers, fallback_all=False)
    answers = uw.summarize_answers(disease, body.answers)
    scenarios = []
    for item in matches or disease["scenarios"]:
        outcomes = item["outcomes"]
        summary = whatsapp_share.medical_uw_summary(
            client=body.client, disease_zh=disease["name_zh"], disease_en=disease["name_en"],
            scenario_label=item["label_zh"], outcomes=outcomes, product_labels=uw.PRODUCT_LABELS,
            answer_rows=answers, extra_reqs=disease.get("extra_reqs"),
        )
        scenarios.append(dict(id=item["id"], label=item["label_zh"], note=item.get("note"),
                              summary=summary, outcomes=[
                                  dict(label=label, text=outcomes.get(k, "—"), tone=uw.outcome_tone(outcomes.get(k)))
                                  for k, label in uw.PRODUCT_LABELS.items()
                              ]))
    return dict(automatic=bool(matches), answers=answers, scenarios=scenarios)


@router.get("/recruit")
def packages():
    return rc.load_packages()


class Compare(Input):
    companies: list[str] = Field(min_length=1, max_length=10)
    prospect: str = Field(default="", max_length=100)


@router.post("/recruit")
def compare(body: Compare, user=Depends(current_user)):
    selected = set(body.companies)
    if len(selected) != len(body.companies) or not selected <= {c["id"] for c in rc.list_competitors()}:
        raise HTTPException(422, "請選擇對比公司。")
    return {"summary": rc.whatsapp_summary(body.companies, prospect=body.prospect, agent=user["username"])}


class Report(Input):
    page: Literal["underwriting", "recruit"]
    client: str = Field(default="", max_length=100)
    text: str = Field(min_length=1, max_length=8000)


@router.post("/report")
def report(body: Report, user=Depends(current_user)):
    # Never trigger the legacy renderer's network font fallback.
    if not any(Path(path).is_file() for path in client_pdf._FONT_CANDIDATES if path):
        raise HTTPException(503, "伺服器未安裝中文字體，請先複製摘要。")
    title, footer = (
        ("健康狀況討論摘要", "只供參考，並非正式核保決定；最終以保險公司核保為準。")
        if body.page == "underwriting" else
        ("新人 Package 對比報告", "非正式報價；實際以各公司最新條款及合約為準。")
    )
    data = client_pdf.build_client_pdf(title=title, body=body.text, client=body.client,
                                      agent=user["username"], footer=footer)
    return attachment(data, title + ".pdf")
