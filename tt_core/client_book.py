"""FWD portal client / policy book — parse, classify, remind, WhatsApp drafts.

Portal exports are one row per coverage (保障) under a policy (保單編號).
Real client files must never be committed; tests use synthetic CSV only.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from tt_core.protection_gap import CORE_PILLARS, STATUS_LABELS

HEADERS = (
    "營業員編號", "營業員名字", "關係", "英文姓名", "中文姓名", "性別", "可直銷",
    "出生日期", "手提電話", "電郵", "保單編號", "舊保單編號", "保單狀態",
    "冷靜期内退保日期", "保障生效日期", "保費到期日", "下個保單周年日", "期滿日",
    "繳費週期", "保費假期", "APL", "保障", "保障名稱", "保障狀態", "被保人",
    "簽發日期", "貨幣", "每期保費", "附加保費",
)

_FORMULA = re.compile(r'^="?(.*?)"?$')
_DATE_FMTS = ("%d-%b-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")
COMPANY = "FWD"

# Order matters: more specific product names before broad「壽」.
_PILLAR_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("醫療保險", ("醫療", "衛您", "醫家保", "倍衛您", "尊衛您", "更衛您", "門診")),
    ("危疾保險", ("危疾", "癌症", "三重危疾", "危疾應援", "危疾全")),
    ("意外保險", ("意外", "accident", "人身意外")),
    ("人壽保險", ("壽險", "匯聚", "年金", "智盈", "自主保", "定期保障", "人壽", "儲蓄")),
]


def clean_cell(value: Any) -> str:
    text = str(value or "").strip()
    if not text or text in {"-", "—", "N/A", "n/a", "NULL"}:
        return ""
    match = _FORMULA.match(text)
    if match:
        text = match.group(1).strip().strip('"')
    return text


def parse_date(value: Any) -> date | None:
    text = clean_cell(value)
    if not text:
        return None
    for fmt in _DATE_FMTS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_money(value: Any) -> float:
    text = clean_cell(value).replace(",", "")
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def classify_pillar(benefit_name: str) -> str:
    name = clean_cell(benefit_name).lower()
    for pillar, needles in _PILLAR_RULES:
        if any(n.lower() in name for n in needles):
            return pillar
    return "其他"


def person_key(*, name_zh: str, name_en: str, phone: str, dob: date | None) -> str:
    raw = "|".join([
        clean_cell(name_zh),
        clean_cell(name_en).upper(),
        clean_cell(phone),
        dob.isoformat() if dob else "",
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def cover_id(policy_no: str, benefit_seq: str) -> str:
    return f"{clean_cell(policy_no)}:{clean_cell(benefit_seq) or '1'}"


def parse_portal_csv(raw: bytes | str, *, max_rows: int = 30_000) -> dict[str, Any]:
    """Parse FWD portal client-list CSV into people + covers."""
    if isinstance(raw, bytes):
        if not 0 < len(raw) <= 8 * 1024 * 1024:
            raise ValueError("請使用非空白、8 MB 以內嘅檔案。")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp950")
    else:
        text = raw
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("檔案冇標題列。")
    missing = [h for h in ("中文姓名", "英文姓名", "保單編號", "保障名稱") if h not in reader.fieldnames]
    if missing:
        raise ValueError(f"缺少欄位：{', '.join(missing)}")

    people: dict[str, dict[str, Any]] = {}
    covers: list[dict[str, Any]] = []
    skipped = 0
    for index, row in enumerate(reader, start=2):
        if index - 1 > max_rows:
            raise ValueError(f"超過 {max_rows} 行，請分拆後再試。")
        name_zh = clean_cell(row.get("中文姓名"))
        name_en = clean_cell(row.get("英文姓名"))
        policy_no = clean_cell(row.get("保單編號"))
        benefit = clean_cell(row.get("保障名稱"))
        if not policy_no or not benefit or not (name_zh or name_en):
            skipped += 1
            continue
        dob = parse_date(row.get("出生日期"))
        phone = clean_cell(row.get("手提電話"))
        key = person_key(name_zh=name_zh, name_en=name_en, phone=phone, dob=dob)
        if key not in people:
            people[key] = {
                "person_key": key,
                "name_zh": name_zh,
                "name_en": name_en,
                "display_name": name_zh or name_en,
                "gender": clean_cell(row.get("性別")),
                "dob": dob.isoformat() if dob else None,
                "phone": phone,
                "email": clean_cell(row.get("電郵")),
            }
        seq = clean_cell(row.get("保障")) or "1"
        premium_due = parse_date(row.get("保費到期日"))
        covers.append({
            "cover_id": cover_id(policy_no, seq),
            "person_key": key,
            "agent_code": clean_cell(row.get("營業員編號")),
            "agent_name": clean_cell(row.get("營業員名字")),
            "relation": clean_cell(row.get("關係")),
            "policy_no": policy_no,
            "old_policy_no": clean_cell(row.get("舊保單編號")),
            "policy_status": clean_cell(row.get("保單狀態")),
            "benefit_status": clean_cell(row.get("保障狀態")),
            "benefit_seq": seq,
            "benefit_name": benefit,
            "pillar": classify_pillar(benefit),
            "insured_name": clean_cell(row.get("被保人")) or name_zh or name_en,
            "currency": clean_cell(row.get("貨幣")) or "港幣",
            "premium": parse_money(row.get("每期保費")),
            "premium_due": premium_due.isoformat() if premium_due else None,
            "anniversary": (d.isoformat() if (d := parse_date(row.get("下個保單周年日"))) else None),
            "maturity": (d.isoformat() if (d := parse_date(row.get("期滿日"))) else None),
            "payment_cycle": clean_cell(row.get("繳費週期")),
            "effective_date": (d.isoformat() if (d := parse_date(row.get("保障生效日期"))) else None),
            "issue_date": (d.isoformat() if (d := parse_date(row.get("簽發日期"))) else None),
            "cool_off": (d.isoformat() if (d := parse_date(row.get("冷靜期内退保日期"))) else None),
            "premium_holiday": clean_cell(row.get("保費假期")),
            "apl": clean_cell(row.get("APL")),
            "loading": clean_cell(row.get("附加保費")),
            "direct_sell": clean_cell(row.get("可直銷")),
            "company": COMPANY,
        })

    if not covers:
        raise ValueError("搵唔到有效保單列，請核對係咪 portal 客戶名單。")

    return {
        "people": list(people.values()),
        "covers": covers,
        "person_count": len(people),
        "cover_count": len(covers),
        "policy_count": len({c["policy_no"] for c in covers}),
        "skipped": skipped,
        "agent_codes": sorted({c["agent_code"] for c in covers if c["agent_code"]}),
    }


def active_covers(covers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        c for c in covers
        if (c.get("policy_status") or "") in ("", "生效")
        and (c.get("benefit_status") or "") in ("", "生效")
    ]


def pillars_for_covers(covers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Presence-based gap (B): no income → missing vs present only."""
    held = {c["pillar"] for c in active_covers(covers) if c.get("pillar") in CORE_PILLARS}
    out = []
    for pillar in CORE_PILLARS:
        ok = pillar in held
        status = "ok" if ok else "missing"
        out.append({
            "保單類型": pillar,
            "短名": pillar.replace("保險", ""),
            "status": status,
            "status_label": STATUS_LABELS[status],
            "已有保額": 0.0,
            "建議保額": 0.0,
            "present": ok,
        })
    return out


def upsell_opportunities(covers: list[dict[str, Any]]) -> list[str]:
    return [p["保單類型"] for p in pillars_for_covers(covers) if p["status"] == "missing"]


def policies_for_gap(covers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for c in active_covers(covers):
        pillar = c.get("pillar") or "其他"
        if pillar not in CORE_PILLARS and pillar != "其他":
            pillar = "其他"
        rows.append({
            "保單類型": pillar if pillar in CORE_PILLARS + ["其他"] else "其他",
            "保險公司": c.get("company") or COMPANY,
            "保額": 0.0,
            "保費": float(c.get("premium") or 0),
            "產品": c.get("benefit_name") or "",
            "保單編號": c.get("policy_no") or "",
        })
    return rows


def group_policies(covers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse benefits under one policy for the emergency card."""
    buckets: dict[str, dict[str, Any]] = {}
    for c in covers:
        no = c["policy_no"]
        bucket = buckets.setdefault(no, {
            "policy_no": no,
            "old_policy_no": c.get("old_policy_no") or "",
            "policy_status": c.get("policy_status") or "",
            "currency": c.get("currency") or "",
            "premium_due": c.get("premium_due"),
            "anniversary": c.get("anniversary"),
            "payment_cycle": c.get("payment_cycle") or "",
            "company": c.get("company") or COMPANY,
            "benefits": [],
            "premium_total": 0.0,
        })
        bucket["benefits"].append({
            "seq": c.get("benefit_seq") or "",
            "name": c.get("benefit_name") or "",
            "status": c.get("benefit_status") or "",
            "pillar": c.get("pillar") or "其他",
            "premium": float(c.get("premium") or 0),
        })
        bucket["premium_total"] += float(c.get("premium") or 0)
        if c.get("premium_due") and (
            not bucket["premium_due"] or str(c["premium_due"]) < str(bucket["premium_due"])
        ):
            bucket["premium_due"] = c["premium_due"]
    return sorted(buckets.values(), key=lambda p: p["policy_no"])


def _as_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return parse_date(value)


def birthday_today(person: dict[str, Any], today: date) -> bool:
    dob = _as_date(person.get("dob"))
    if not dob:
        return False
    if dob.month == 2 and dob.day == 29 and today.month == 2 and today.day == 28:
        # Non-leap years: treat Feb 28 as the greeting day.
        try:
            date(today.year, 2, 29)
            return False
        except ValueError:
            return True
    return dob.month == today.month and dob.day == today.day


def renewals_due(
    covers: list[dict[str, Any]],
    today: date,
    *,
    within_days: int = 30,
) -> list[dict[str, Any]]:
    end = today + timedelta(days=within_days)
    seen: dict[str, dict[str, Any]] = {}
    for c in active_covers(covers):
        due = _as_date(c.get("premium_due"))
        if not due or due < today or due > end:
            continue
        no = c["policy_no"]
        prev = seen.get(no)
        if prev is None or due < _as_date(prev["premium_due"]):  # type: ignore[arg-type]
            seen[no] = {
                "policy_no": no,
                "premium_due": due.isoformat(),
                "days_left": (due - today).days,
                "currency": c.get("currency") or "",
                "premium": float(c.get("premium") or 0),
                "payment_cycle": c.get("payment_cycle") or "",
                "benefit_name": c.get("benefit_name") or "",
                "person_key": c.get("person_key") or "",
            }
    return sorted(seen.values(), key=lambda r: (r["premium_due"], r["policy_no"]))


def whatsapp_birthday(person: dict[str, Any], *, agent: str = "") -> str:
    name = person.get("display_name") or person.get("name_zh") or person.get("name_en") or "你"
    agent_bit = f"\n— {agent}" if agent else ""
    return (
        f"🎂 生日快樂，{name}！\n"
        f"祝你新一歲身心健康、事事順利。有咩保障想覆核，隨時搵我 🙂"
        f"{agent_bit}"
    )


def whatsapp_renewal(
    person: dict[str, Any],
    renewal: dict[str, Any],
    *,
    agent: str = "",
) -> str:
    name = person.get("display_name") or person.get("name_zh") or person.get("name_en") or "你"
    due = renewal.get("premium_due") or ""
    policy = renewal.get("policy_no") or ""
    cycle = renewal.get("payment_cycle") or "本期"
    currency = renewal.get("currency") or ""
    premium = renewal.get("premium") or 0
    money = f"{currency} {premium:,.2f}" if premium else ""
    agent_bit = f"\n— {agent}" if agent else ""
    lines = [
        f"你好 {name}，",
        f"提醒你保單 {policy} 嘅續保保費將於 {due} 到期（{cycle}）。",
    ]
    if money:
        lines.append(f"參考金額：{money}（以保單／公司通知為準）。")
    lines += [
        "請準時繳交，避免保障中斷。如已繳或有疑問，覆我一聲就得 🙂",
        agent_bit.lstrip("\n") if agent_bit else "",
    ]
    return "\n".join(line for line in lines if line)


def whatsapp_upsell(person: dict[str, Any], missing: list[str], *, agent: str = "") -> str:
    name = person.get("display_name") or person.get("name_zh") or person.get("name_en") or "你"
    labels = "、".join(m.replace("保險", "") for m in missing) or "保障"
    agent_bit = f"\n— {agent}" if agent else ""
    return (
        f"你好 {name}，\n"
        f"覆核過你而家嘅保障組合，似乎仲未齊 *{labels}* 方面。\n"
        f"方便嘅話約你傾吓點補最啱，其他公司保單你都可以一齊帶埋嚟對照 🙂"
        f"{agent_bit}"
    )


def summarize_book(people: list[dict], covers: list[dict], today: date) -> dict[str, Any]:
    by_person: dict[str, list[dict]] = defaultdict(list)
    for c in covers:
        by_person[c["person_key"]].append(c)
    birthdays = []
    renewals = []
    upsells = []
    for person in people:
        key = person["person_key"]
        own = by_person.get(key) or []
        if birthday_today(person, today):
            birthdays.append(person)
        for item in renewals_due(own, today):
            renewals.append({**item, "person": person})
        missing = upsell_opportunities(own)
        if missing:
            upsells.append({"person": person, "missing": missing})
    return {
        "person_count": len(people),
        "cover_count": len(covers),
        "policy_count": len({c["policy_no"] for c in covers}),
        "birthdays_today": birthdays,
        "renewals_30d": renewals,
        "upsell_count": len(upsells),
        "upsells": upsells,
    }
