"""Synthetic FWD portal CSV parsing — no real client data."""

from datetime import date
from pathlib import Path

from tt_core import client_book as book
from tt_core.client_pdf import build_lifesaver_pdf

SAMPLE = Path(__file__).resolve().parents[1] / "templates" / "fwd_client_list_sample.csv"


def test_parse_portal_sample():
    parsed = book.parse_portal_csv(SAMPLE.read_bytes())
    assert parsed["person_count"] == 3
    assert parsed["policy_count"] == 3
    assert parsed["cover_count"] == 4
    assert parsed["agent_codes"] == ["10001"]
    chan = next(p for p in parsed["people"] if p["name_zh"] == "陳大文")
    assert chan["phone"] == "91234567"
    assert chan["dob"] == "1990-03-15"
    medical = [c for c in parsed["covers"] if "醫療" in c["benefit_name"]]
    assert medical and medical[0]["pillar"] == "醫療保險"
    assert any(c["pillar"] == "意外保險" for c in parsed["covers"])
    assert any(c["pillar"] == "危疾保險" for c in parsed["covers"])
    assert any(c["pillar"] == "人壽保險" for c in parsed["covers"])


def test_upsell_and_renewals():
    parsed = book.parse_portal_csv(SAMPLE.read_bytes())
    # 陳大文 has medical + accident → missing life + CI
    person = next(p for p in parsed["people"] if p["name_zh"] == "陳大文")
    own = [c for c in parsed["covers"] if c["person_key"] == person["person_key"]]
    missing = book.upsell_opportunities(own)
    assert "人壽保險" in missing and "危疾保險" in missing
    assert "醫療保險" not in missing and "意外保險" not in missing
    renewals = book.renewals_due(own, date(2027, 3, 15), within_days=30)
    assert renewals and renewals[0]["policy_no"] == "80000001"
    assert renewals[0]["days_left"] == 17


def test_birthday_and_whatsapp():
    person = {
        "display_name": "陳大文", "name_zh": "陳大文", "dob": "1990-03-15", "phone": "91234567",
    }
    assert book.birthday_today(person, date(2026, 3, 15))
    assert not book.birthday_today(person, date(2026, 3, 16))
    text = book.whatsapp_birthday(person, agent="Tim")
    assert "陳大文" in text and "生日快樂" in text
    renewal = {
        "policy_no": "80000001", "premium_due": "2027-04-01", "payment_cycle": "每年",
        "currency": "港幣", "premium": 6100,
    }
    renew = book.whatsapp_renewal(person, renewal, agent="Tim")
    assert "80000001" in renew and "2027-04-01" in renew
    assert "危疾" in book.whatsapp_upsell(person, ["危疾保險"])


def test_lifesaver_pdf_bytes():
    from tt_core.client_pdf import pillar_status_pie_png

    parsed = book.parse_portal_csv(SAMPLE.read_bytes())
    person = parsed["people"][0]
    covers = [c for c in parsed["covers"] if c["person_key"] == person["person_key"]]
    pillars = book.pillars_for_covers(covers)
    pie = pillar_status_pie_png(pillars)
    assert pie.startswith(b"\x89PNG")
    assert len(pie) > 1000
    pdf = build_lifesaver_pdf(
        person=person,
        policies=book.group_policies(covers),
        pillars=pillars,
        upsell=book.upsell_opportunities(covers),
        agent="Demo",
    )
    assert pdf.startswith(b"%PDF")
    # Pie PNG is embedded as an image XObject
    assert b"/Image" in pdf or b"XObject" in pdf
    assert len(pdf) > 8_000
