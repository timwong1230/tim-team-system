"""Stateless proposal previews and downloads. Never persist an illustration."""

import base64
import binascii
import json
from pathlib import Path
import re
import subprocess
import sys
from threading import BoundedSemaphore
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from tt_core import client_pdf, medical_finance, proposal, proposal_offers, proposal_pdf
from tt_core.yingju_angles import SELLING_ANGLES

from .auth import current_user

router = APIRouter(prefix="/proposals", dependencies=[Depends(current_user)])
MAX_PDF = 3 * 1024 * 1024
MAX_ENCODED = MAX_PDF * 4 // 3
_parse_slot = BoundedSemaphore(1)


def _local_offers(quarter=None):
    return proposal_offers.default_catalog(quarter or proposal_offers.current_quarter_key(), "customer")


# Configure once for this FastAPI process. The legacy default looks up Sheets
# through tt_core.data; don't temporarily swap a shared loader per request.
proposal_offers._load_customer_catalog = _local_offers


def _medical_options(product):
    if product["premium_source"] == "table":
        plan = medical_finance.get_plan(product["finance_plan_id"])
        return {key: plan[key] for key in (
            "levels", "default_level", "deductibles", "default_deductible", "note",
        )}
    return {"levels": product["levels"], "default_level": product["levels"][0]}


@router.get("/catalog")
def catalog():
    return {
        **proposal.load_catalog(),
        "medical": [{**p, **_medical_options(p)} for p in proposal.products_in("medical")],
        "purposes": SELLING_ANGLES,
        "fx": proposal.FX_DEFAULT,
        "max_pdf_bytes": MAX_PDF,
    }


Amount = Annotated[float, Field(ge=0, le=999_999_999, allow_inf_nan=False)]
Code = Annotated[str, Field(min_length=1, max_length=40)]


class Client(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    client_name: str = Field(default="", max_length=24, pattern=r"^[^\x00-\x1f]*$")
    occupation: str = Field(default="", max_length=30, pattern=r"^[^\x00-\x1f]*$")
    age: int = Field(ge=0, le=80)
    gender: Literal["女", "男"]


class Protection(Client):
    kind: Literal["full_protection"]
    medical_id: Code | None = None
    medical_level: Code | None = None
    medical_deductible: int | None = None
    medical_annual_hkd: Amount | None = None
    ci_id: Code | None = None
    ci_sa_usd: float | None = Field(None, ge=15_000, le=1_500_000)
    ci_pay_term: int | None = None
    ci_annual_hkd: Amount | None = None
    accident_id: Code | None = None
    accident_sa_hkd: Amount | None = None
    accident_annual_hkd: Amount | None = None
    life_id: Code | None = None
    life_sa_hkd: Amount | None = None
    life_pay_term: int | None = None
    life_annual_hkd: Amount | None = None


class Saving(Client):
    kind: Literal["saving"]
    saving_id: Code
    purpose: Code
    annual_hkd: Amount | None = None
    annual_usd: Amount | None = None
    pdf_base64: str | None = Field(None, max_length=MAX_ENCODED)


_draft = TypeAdapter(Annotated[Protection | Saving, Field(discriminator="kind")])


async def _read_draft(request: Request):
    # Limit the actual stream before JSON decoding, including chunked requests.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_ENCODED + 8192:
            raise HTTPException(413, "檔案太大，請上載 3 MB 以內嘅 PDF。")
        body.extend(chunk)
    try:
        return _draft.validate_json(body)
    except ValidationError:
        raise HTTPException(422, "請核對客戶資料、保額同年保費。") from None


def _product(category, product_id):
    product = proposal.get_product(category, product_id)
    if not product:
        raise HTTPException(422, "請揀產品目錄入面嘅計劃。")
    return product


def _protection(draft):
    args = draft.model_dump(exclude={"kind"}, exclude_none=True)
    if not any([draft.medical_id, draft.ci_id, draft.accident_id, draft.life_id]):
        raise HTTPException(422, "請揀最少一項保障。")
    for key in ("medical", "ci", "accident", "life"):
        product_id = args.get(f"{key}_id")
        if not product_id:
            if any(field.startswith(f"{key}_") for field in args):
                raise HTTPException(422, "請先揀相應嘅保障產品。")
            continue
        product = _product("critical_illness" if key == "ci" else key, product_id)
        term = args.get(f"{key}_pay_term")
        if term is not None and term not in product["pay_terms"]:
            raise HTTPException(422, "呢個產品唔適用所選供款年期。")
        if key == "medical":
            options = _medical_options(product)
            if (draft.medical_level and draft.medical_level not in options["levels"]
                    or draft.medical_deductible is not None
                    and draft.medical_deductible not in options.get("deductibles", [])
                    or product["premium_source"] == "table" and draft.medical_annual_hkd is not None):
                raise HTTPException(422, "請核對醫療保障級別、自付費同保費來源。")
    return proposal.build_protection_proposal(**args, include_life=bool(draft.life_id))


def _parse_illustration(raw):
    """Worker only: bound native PDF parsing and keep PyMuPDF off ASGI threads."""
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (6, 6))
    import pymupdf
    from tt_core.yingju_proposal_parse import parse_yingju_illustration_pdf

    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        if doc.needs_pass or not 1 <= len(doc) <= 80:
            return None
        summary = "".join(doc[i].get_text() for i in range(min(len(doc), 3)))
        if (not re.search(r"盈聚.?\s*天下\s*II\s*保險計劃\s*[-–－]\s*5\s*年供", summary)
                or not re.search(r"保單貨幣[︰：:]\s*美元", summary)):
            return None
    parsed = parse_yingju_illustration_pdf(raw)
    meta = parsed["meta"]
    if (meta["currency"] != "USD" or not 0 < parsed["annual_usd"] <= 999_999_999
            or not 0 <= meta["age"] <= 80 or not meta["gender"]
            or parsed["year6_sv_usd"] is None):
        return None
    # The story calculator assumes equal consecutive annual withdrawals.
    if parsed["has_withdrawal_scenario"] and (
        parsed["withdraw_end_year"] - parsed["withdraw_start_year"] + 1 != parsed["withdraw_years"]
        or any(r["withdraw_usd"] not in (0, parsed["withdraw_usd"]) for r in parsed["withdrawal_rows"])
    ):
        return None
    return parsed


def _illustration(encoded):
    error = HTTPException(422, "讀唔到完整嘅盈聚‧天下 II 美元 5 年供利益說明。請用未加密、80 頁以內嘅 PDF，提款須每年等額。")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise error from None
    if not raw.startswith(b"%PDF-") or len(raw) > MAX_PDF:
        raise error
    if not _parse_slot.acquire(blocking=False):
        raise HTTPException(503, "正處理另一份利益說明，請稍後再試。")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "m2_api.proposals"], input=raw, timeout=10,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, env={},
            cwd=Path(__file__).resolve().parents[1],
        )
        return json.loads(proc.stdout)
    except (subprocess.SubprocessError, ValueError):
        raise error from None
    finally:
        _parse_slot.release()


def _build(draft=Depends(_read_draft)):
    if isinstance(draft, Protection):
        return _protection(draft)
    product = _product("saving", draft.saving_id)
    if draft.purpose not in SELLING_ANGLES:
        raise HTTPException(422, "請揀合適嘅儲蓄目標。")
    args = draft.model_dump(exclude={"kind", "pdf_base64"}, exclude_none=True)
    if draft.saving_id == "yingju5":
        if not draft.pdf_base64 or draft.annual_usd is not None or draft.annual_hkd is not None:
            raise HTTPException(422, "盈聚年供只可由上載嘅官方利益說明 PDF 讀取。")
        args["illustration"] = _illustration(draft.pdf_base64)
    elif (draft.pdf_base64 is not None
          or ("annual_hkd" in args) != (product["currency"] == "HKD")
          or ("annual_usd" in args) != (product["currency"] == "USD")):
        raise HTTPException(422, "請按產品貨幣輸入年供。")
    return proposal.build_saving_proposal(**args)


@router.post("/preview")
def preview(plan=Depends(_build)):
    return {**plan, "whatsapp": proposal.proposal_whatsapp(plan) if plan["ready"] else ""}


@router.post("/pdf")
def pdf(plan=Depends(_build), user=Depends(current_user)):
    if not plan["ready"]:
        raise HTTPException(422, "請先補齊保費同保障資料。")
    # Do not allow the legacy font resolver to download a fallback.
    if not any(path and Path(path).is_file() for path in client_pdf._FONT_CANDIDATES):
        raise HTTPException(503, "暫時未有中文字體，請聯絡管理員。")
    content = proposal_pdf.build_proposal_pdf(plan, agent=user["username"])
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="proposal.pdf"',
        "Cache-Control": "private, no-store",
    })


if __name__ == "__main__":
    illustration = _parse_illustration(sys.stdin.buffer.read(MAX_PDF + 1))
    if not illustration:
        sys.exit(1)
    print(json.dumps(illustration, allow_nan=False))
