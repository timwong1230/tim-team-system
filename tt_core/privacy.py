"""Fixed case labels for views outside the owner's private workspace."""

from tt_core.constants import RECRUIT_STAGES, SALES_STAGES, TRACK_RECRUIT, TRACK_SALES


def case_progress(row) -> str:
    """Never echo arbitrary sheet values in place of a track or stage."""
    track = str(row.get("track", ""))
    stage = str(row.get("stage", ""))
    labels = []
    if track in (TRACK_SALES, TRACK_RECRUIT):
        labels.append(track)
    if stage in SALES_STAGES or stage in RECRUIT_STAGES:
        labels.append(stage)
    return "｜".join(labels) or "階段未明"


def action_label(action) -> str:
    """Free-text next actions can contain names or notes. Return only fixed labels."""
    text = str(action or "").strip().lower()
    if not text:
        return "未填寫下一步"
    for label in (
        "約簽單", "簽單", "帶去見經理", "見經理", "報考試", "拆抗拒", "約聽 concept",
        "約見", "安排面談", "面談", "見面", "WhatsApp", "致電", "電話", "補文件",
    ):
        if label.lower() in text:
            return label
    return "其他跟進"
