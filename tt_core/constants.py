"""Shared constants for TIM TEAM system."""

INACTIVE_MEMBERS = ["Wilson", "Catherine", "Maggie"]

# Can log in to look around, but not a TIM TEAM downline — hidden from
# Dashboard／打卡／業績／招募 team lists. KK is Tim's upline.
ROSTER_HIDDEN = ["KK"]


def is_roster_hidden(username: str) -> bool:
    key = str(username or "").strip().lower()
    return key in {n.lower() for n in ROSTER_HIDDEN}

# Temporarily skip from 打卡 weekly challenge (fines / MVP / war report / 欠活動)
# Can still log in and check in; just not scored in the challenge for now.
CHECKIN_CHALLENGE_SKIP = ["KK", "Bella", "Royce"]

# Trial login — can sign in, but never appears on 打卡／業績／招募 team lists
GUEST_ROLE = "Guest"
GUEST_USERNAMES = ["guest"]
GUEST_PASSWORD = "1234"

# Seeded into users sheet on init / first login if missing
# (username, password, role)
SEED_USERS = [
    ("Admin", "admin123", "Leader"),
    ("Tim", "1234", "Member"),
    ("Oscar", "1234", "Member"),
    ("KK", "1234", "Member"),
    ("Royce", "1234", "Member"),
    ("Bella", "1234", "Member"),
    ("guest", "1234", "Guest"),
]

MDRT_TARGET = 512_800
Q1_TARGET = 88_000
# 2027 team challenges (龍虎榜)
CHALLENGE_YEAR = 2027
Q1_VA_PRIZE = 8_800
MDRT_FIRST_PRIZE = 20_000  # first eligible member to reach MDRT
# Documented past MDRT (Tim: 2022 and 2023). Leader can edit the saved list.
MDRT_CHALLENGE_PRIOR_DEFAULT = ["Tim"]
MDRT_PRIOR_SETTING_KEY = "mdrt_challenge_prior"
MDRT_PRIOR_NONE = "(none)"
RECRUIT_NEW_JOINER_MIN_POLICIES = 2
# Qualified new recruits → recruiter cash bonus (HKD). 6 means 6 or more.
RECRUIT_BONUS_TABLE = (
    (1, 3_000),
    (2, 8_000),
    (3, 13_000),
    (4, 18_000),
    (5, 23_000),
    (6, 28_000),
)
WEEKLY_MIN_ACTS = 3
WEEKLY_PENALTY = 100
# Per-member yearly recruit goal (Dashboard progress bar)
RECRUIT_YEAR_TARGET = 2


def q1_challenge_months(year: int = CHALLENGE_YEAR) -> list[str]:
    """Jan–Mar month keys for the challenge year's Q1 FYC."""
    return [f"{int(year)}-01", f"{int(year)}-02", f"{int(year)}-03"]


def parse_prior_mdrt(raw) -> list[str]:
    """Saved prior-MDRT names. Missing setting uses the default list."""
    if raw is None:
        return list(MDRT_CHALLENGE_PRIOR_DEFAULT)
    text = str(raw).strip()
    if not text or text == MDRT_PRIOR_NONE:
        return []
    names = []
    seen = set()
    for part in text.replace("，", ",").split(","):
        name = part.strip()
        key = name.lower()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names


def encode_prior_mdrt(names) -> str:
    cleaned = parse_prior_mdrt(",".join(str(n).strip() for n in (names or []) if str(n).strip()))
    return ",".join(cleaned) if cleaned else MDRT_PRIOR_NONE


def is_prior_mdrt(username: str, prior_names) -> bool:
    key = str(username or "").strip().lower()
    return bool(key) and key in {str(n).strip().lower() for n in (prior_names or [])}


def recruit_challenge_bonus(count) -> int:
    """Cash bonus for qualified recruits. 0 below 1; 6+ pays the top tier."""
    try:
        n = int(float(count or 0))
    except (TypeError, ValueError):
        return 0
    if n <= 0:
        return 0
    if n >= 6:
        return 28_000
    return dict(RECRUIT_BONUS_TABLE)[n]

ACTIVITY_TYPES = [
    "見面 (1分)",
    "傾保險 (2分)",
    "傾招募 (2分)",
    "新人報考試 (3分)",
    "簽單 (5分)",
    "新人出code (8分)",
]

# Pipeline tracks for check-in
TRACK_SALES = "做數"
TRACK_RECRUIT = "招募"

SALES_ACTIVITY_TYPES = ["見面 (1分)", "傾保險 (2分)", "簽單 (5分)"]
RECRUIT_ACTIVITY_TYPES = ["傾招募 (2分)", "新人報考試 (3分)", "新人出code (8分)"]

SALES_STAGES = [
    "3Q",
    "Fact finding",
    "落 concept",
    "落 Sales Kit",
    "Handling Rejection",
    "Closing",
]

RECRUIT_STAGES = [
    "Recruitment 3Q",
    "Fact Finding",
    "講 Recruitment Kit",
    "見經理",
    "報考試",
    "出 Code",
]

TEMPLATE_FACTFIND = (
    "【Fact find background】\n"
    "Name: \n\n"
    "1. 性格：\n\n"
    "2. 工作情況（職業／人工／年資）：\n\n"
    "3. 家庭現況（家庭人物關係圖）：\n\n"
    "4. 興趣：\n\n"
    "5. 人生最大經歷／轉捩點：\n\n"
    "6. 未來目標／想做的事情：\n\n"
    "7. 未來關心／擔心的事情：\n\n"
    "8. ⚠️ prepare 切入主題角度 — 用咩切入？：\n\n"
    "9. 已買保險？（病歷紀錄）：\n\n"
    "10. 邊間公司：\n\n"
    "11. 同 agent 關係：\n\n"
    "12. 落咗咩 sales concept：\n\n"
    "13. 點跟進客人 follow up：\n\n"
    "14. 經過今日之後嘅了解，你哋彼此嘅熟悉程度：\n\n"
    "15. ⚠️ 約 next appointment／活動：日子："
)

# Alias — sales + recruit both use the same 15 fact-find questions
TEMPLATE_SALES = TEMPLATE_FACTFIND
TEMPLATE_RECRUIT = TEMPLATE_FACTFIND

TEMPLATE_NEWBIE = TEMPLATE_FACTFIND

# Common FWD Iris / production-report header aliases (case-insensitive match)
IRIS_AGENT_ALIASES = [
    "agent name",
    "agent",
    "advisor name",
    "advisor",
    "consultant",
    "顧問姓名",
    "代理人姓名",
    "代理人",
    "姓名",
    "name",
    "member name",
    "producer name",
]

IRIS_CODE_ALIASES = [
    "agent code",
    "agent no",
    "agent number",
    "advisor code",
    "代理人編號",
    "顧問編號",
    "code",
    "staff code",
    "producer code",
]

# Prefer MTD Completion FYC — NEVER MTD Submission / MTD_Sub_FYC
# Daily production report column: MTD_Comp_FYC (also MTD-COMPLETION)
IRIS_MONTHLY_COMPLETION_ALIASES = [
    "mtd comp fyc",
    "mtd_comp_fyc",
    "mtdcompfyc",
    "mtd comp",
    "mtd_comp",
    "comp fyc",
    "mtd-completion",
    "mtd completion",
    "mtd_completion",
    "mtd completion fyc",
    "mtd-completion fyc",
    "fyc mtd completion",
    "mtd fyc completion",
    "monthly completion",
    "month completion",
    "completion monthly",
    "monthly complete",
    "本月完成",
    "當月完成",
    "每月完成",
    "月度完成",
    "本月 completion",
    "當月 completion",
]

# MDRT Progress Report: Total Credit eligible for MDRT
MDRT_CREDIT_ALIASES = [
    "total credit eligible for mdrt",
    "credit eligible for mdrt",
    "total credit eligible",
    "eligible for mdrt",
    "mdrt credit",
    "total mdrt credit",
    "mdrt total credit",
    "total credit",
]

# YTD Completion → Team FYC / yearly MDRT progress
IRIS_YTD_COMPLETION_ALIASES = [
    "ytd completion",
    "year to date completion",
    "ytd complete",
    "yearly completion",
    "ytd",
    "year-to-date completion",
    "累積完成",
    "全年完成",
    "年累完成",
    "ytd 完成",
]

# Fallback FYC aliases (still reject submission columns)
IRIS_FYC_ALIASES = [
    "fyc",
    "first year commission",
    "fy commission",
    "首年佣金",
    "佣金",
    "commission",
    "ape",
    "anp",
    "fyp",
    "production",
    "業績",
    "amount",
    "total fyc",
    "completion",
]

# Columns that must not be used as FYC / completion
IRIS_FYC_REJECT_SUBSTR = [
    "mtd sub fyc",
    "mtd_sub_fyc",
    "mtd sub",
    "mtd_sub",
    "sub fyc",
    "sub_fyc",
    "submission",
    "submit",
    "submitted",
    "呈報",
    "提交",
    "報送",
]

IRIS_MONTH_ALIASES = [
    "month",
    "production month",
    "period",
    "業績月份",
    "月份",
    "yr mo",
    "year month",
]

# Special month key storing Iris YTD Completion per agent
IRIS_YTD_MONTH_KEY = "YTD"

# Special month key: 2027 MDRT temporary progress (plan bonus + other credit)
MDRT_PROGRESS_MONTH_KEY = "MDRT_2027"

# Dashboard Team SC (manual override stored in system_settings)
TEAM_SC_SETTING_KEY = "team_sc"

SHEET_SCHEMAS = {
    "coach_knowledge": ["id", "doc_id", "title", "part", "text", "pages", "uploaded_by", "uploaded_at"],
    "users": ["username", "password", "role", "team", "recruit", "avatar", "last_read", "must_change"],
    "monthly_fyc": ["id", "username", "month", "amount", "source", "updated_at"],
    "activities": ["id", "username", "date", "type", "points", "note", "timestamp",
                   "customer_id", "case_id"],
    "followups": [
        "id",
        "username",
        "track",
        "person",
        "stage",
        "next_action",
        "next_date",
        "status",
        "act_type",
        "note",
        "created_at",
        "updated_at",
        "customer_id",
        "case_id",
        "outcome",
        "activity_id",
        "act_date",
    ],
    "story_ammo": [
        "id",
        "username",
        "date",
        "category",
        "title",
        "knowledge",
        "story_context",
        "nightmare",
        "dream",
        "scenario",
        "timestamp",
    ],
    "quarterly_offers": [
        "id",
        "quarter",
        "kind",
        "title",
        "detail",
        "note",
        "sort",
        "updated_at",
        "section",
    ],
    "iris_agent_map": ["iris_name", "iris_code", "username", "notes"],
    "iris_sync_log": [
        "id",
        "synced_at",
        "synced_by",
        "month",
        "filename",
        "rows_total",
        "rows_matched",
        "rows_updated",
        "status",
        "note",
    ],
    "system_settings": ["id", "key", "value", "updated_at"],
    "common_forms": [
        "id",
        "title",
        "category",
        "filename",
        "mime",
        "drive_file_id",
        "size_bytes",
        "uploaded_by",
        "uploaded_at",
        "note",
    ],
    "prospects": [
        "id",
        "username",
        "list_type",
        "year",
        "quarter",
        "name",
        "selling_products",
        "fyc",
        "recruit_category",
        "factfind",
        "created_at",
        "updated_at",
        "customer_id",
        "case_id",
        "coverage",
        "proposal_url",
    ],
    "book_people": [
        "id",
        "username",
        "person_key",
        "name_zh",
        "name_en",
        "gender",
        "dob",
        "phone",
        "email",
        "updated_at",
    ],
    "book_covers": [
        "id",
        "username",
        "cover_id",
        "person_key",
        "agent_code",
        "agent_name",
        "relation",
        "policy_no",
        "old_policy_no",
        "policy_status",
        "benefit_status",
        "benefit_seq",
        "benefit_name",
        "pillar",
        "insured_name",
        "currency",
        "premium",
        "premium_due",
        "anniversary",
        "maturity",
        "payment_cycle",
        "effective_date",
        "issue_date",
        "cool_off",
        "premium_holiday",
        "apl",
        "loading",
        "direct_sell",
        "company",
    ],
    "book_log": [
        "id",
        "username",
        "imported_at",
        "filename",
        "person_count",
        "cover_count",
        "policy_count",
    ],
}
