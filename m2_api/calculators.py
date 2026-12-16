"""Stateless client-meeting tools. Only the inputs travel back for PDF export."""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from tt_core import cashflow, client_pdf, medical_finance as medical, pfin
from tt_core import protection_gap as gap, whatsapp_share

from .auth import current_user

router = APIRouter(prefix="/calculators", dependencies=[Depends(current_user)])
Amount = Annotated[float, Field(ge=0, le=1_000_000_000_000)]
Name = Annotated[str, Field(max_length=60, pattern=r"^[^\p{Cc}]*$")]
SCENARIOS = ("expected", "pessimistic", "optimistic")


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True, allow_inf_nan=False)


class Cashflow(Inputs):
    page: Literal["cashflow"]
    client: Name = ""
    values: dict[str, Amount]


class Policy(Inputs):
    保單類型: str
    保險公司: Name = ""
    保額: Amount = 0
    保費: Amount = 0


class Gap(Inputs):
    page: Literal["gap"]
    client: Name = ""
    monthly_income: Amount
    targets: dict[str, Amount] = Field(default_factory=dict)
    policies: list[Policy] = Field(max_length=40)


class Medical(Inputs):
    page: Literal["medical"]
    client: Name = ""
    start_age: int = Field(ge=18, le=60)
    gender: Literal["男", "女"]
    plan_id: str
    level: str
    deductible: int
    inflation_pct: float = Field(ge=0, le=5)
    end_age: int = Field(ge=70, le=100)


class Financing(Inputs):
    page: Literal["pfin"]
    client: Name = ""
    premium_usd: float = Field(ge=50_000, le=5_000_000)
    bank_id: str
    interest_rate_pct: float = Field(ge=0, le=15)
    ltv_pct: float = Field(ge=50, le=95)
    apply_promotion: bool
    scenario: str


RequestBody = Annotated[Cashflow | Gap | Medical | Financing, Body(discriminator="page")]


def _max_age(plan):
    if plan.get("strict_age"):
        return max(age for _, _, age in medical.load_plan_premiums(plan["id"]))
    return 100


@router.get("/catalog")
def catalog():
    plans = [
        {**plan, "max_age": _max_age(plan)} for plan in medical.list_plans()
    ]
    banks = [
        dict(id=b["id"], name=b["name"], rate=b["interestRateHKD"]["currentEstimatedRate"],
             ltv_pct=round(b["maxLTV"]["sameCurrencyRatio"] * 100, 2),
             recommended=b.get("isRecommendedForIconV", False))
        for b in pfin.list_banks()
    ]
    return dict(
        income=cashflow.INCOME_ITEMS, expenses=cashflow.EXPENSE_ITEMS,
        types=gap.POLICY_TYPES, pillars=gap.CORE_PILLARS,
        plans=plans, product=medical.load_calibration()["product_name"],
        banks=banks, banks_note=pfin.banks_disclaimer(), illustration=pfin.illustration_meta(),
        scenarios={s: pfin.scenario_label(s) for s in SCENARIOS},
    )


@dataclass
class Report:
    result: dict
    whatsapp: str
    title: str
    footer: str = ""
    pdf_data: dict | None = None


def _cashflow(body: Cashflow) -> Report:
    if body.values.keys() - {item["id"] for item in cashflow.INCOME_ITEMS + cashflow.EXPENSE_ITEMS}:
        raise HTTPException(422, "請核對收支項目。")
    totals = cashflow.calc_cashflow(body.values)
    if not totals["income"] and not totals["expense"]:
        raise HTTPException(422, "請先填入至少一項收入或支出。")
    hint = cashflow.budget_suggestion(totals["cashflow"])

    def lines(items):
        return [(item["label"], body.values.get(item["id"], 0)) for item in items]

    text = whatsapp_share.cashflow_summary(
        client=body.client, **totals, income_lines=lines(cashflow.INCOME_ITEMS),
        expense_lines=lines(cashflow.EXPENSE_ITEMS), format_hkd=cashflow.format_hkd, budget_hint=hint,
    )
    return Report({**totals, "hint": hint}, text, "每月 Cashflow 報告")


def _gap(body: Gap) -> Report:
    if body.targets.keys() - set(gap.CORE_PILLARS) or any(
        policy.保單類型 not in gap.POLICY_TYPES for policy in body.policies
    ):
        raise HTTPException(422, "請核對保障類型。")
    rows = gap.normalize_rows([policy.model_dump() for policy in body.policies])
    targets = {**gap.suggested_targets(body.monthly_income), **body.targets}
    gaps = gap.gap_table(rows, targets)
    pillars = gap.pillar_status(gaps)
    stats = dict(
        pillars=pillars, summary=gap.completeness_summary(pillars),
        total_have=sum(p["已有保額"] for p in pillars), total_gap=sum(p["保障缺口"] for p in pillars),
        total_prem=gap.total_monthly_premium(rows),
    )
    text = whatsapp_share.protection_gap_summary(client=body.client, format_hkd=gap.format_hkd, **stats)
    return Report(
        dict(**stats, gaps=gaps), text, "保障缺口分析報告",
        pdf_data=dict(kind="protection_gap", policies=rows, **stats),
    )


def _medical(body: Medical) -> Report:
    plan = medical.PLAN_CATALOG.get(body.plan_id)
    if not plan or body.level not in plan["levels"] or body.deductible not in plan["deductibles"]:
        raise HTTPException(422, "請核對醫療計劃、保障級別及自付費。")
    # Strict tables return zero (not a free premium) beyond published ages.
    if body.end_age > _max_age(plan):
        raise HTTPException(422, f"呢份保費表只列到實歲 {_max_age(plan)} 歲。")
    options = dict(plan_id=body.plan_id, level=body.level, deductible=body.deductible)
    result = medical.min_annual_savings_usd(
        start_age=body.start_age, gender=body.gender, inflation=body.inflation_pct / 100,
        end_age=body.end_age, **options,
    )
    if result.get("error"):
        raise HTTPException(422, result["error"])
    result["current_hkd"] = medical.medical_annual_hkd(body.start_age, body.gender, **options)
    return Report(
        result, medical.whatsapp_summary(result, client=body.client), "醫療融資試算報告",
        "試算含非保證假設，並非正式報價；實際紅利／退保價值可能較高或較低。",
    )


def _financing(body: Financing) -> Report:
    if not pfin.get_bank(body.bank_id) or body.scenario not in SCENARIOS:
        raise HTTPException(422, "請核對銀行及紅利情景。")
    result = pfin.compute_financing(
        body.premium_usd, body.bank_id, interest_rate_pct=body.interest_rate_pct,
        ltv=body.ltv_pct / 100, apply_promotion=body.apply_promotion, scenario=body.scenario,
    )
    return Report(
        result, pfin.whatsapp_summary(result, client=body.client), "保費融資計劃書",
        result["disclaimer"], dict(kind="pfin", result=result),
    )


def _report(body: RequestBody) -> Report:
    if isinstance(body, Cashflow):
        return _cashflow(body)
    if isinstance(body, Gap):
        return _gap(body)
    if isinstance(body, Medical):
        return _medical(body)
    return _financing(body)


@router.post("")
def calculate(body: RequestBody):
    report = _report(body)
    return dict(page=body.page, result=report.result, whatsapp=report.whatsapp)


@router.post("/pdf")
def pdf(body: RequestBody, user=Depends(current_user)):
    report = _report(body)
    # The legacy renderer falls back to a remote font download. Keep this API local.
    if not any(Path(path).is_file() for path in client_pdf._FONT_CANDIDATES if path):
        raise HTTPException(503, "伺服器未安裝中文字體，請先複製摘要。")
    content = client_pdf.build_client_pdf(
        title=report.title, body=report.whatsapp, client=body.client, agent=user["username"],
        footer=report.footer, pdf_data=report.pdf_data,
    )
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="M2-{body.page}.pdf"',
    })
