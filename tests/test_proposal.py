"""Client proposal builder — Full Protection / Saving Plan."""

from __future__ import annotations

import sys
from pathlib import Path
import _app_src  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def test_catalog_loads():
    from tt_core.proposal import (
        get_product,
        load_catalog,
        missing_data_notes,
        plan_types,
        products_in,
    )

    load_catalog.cache_clear()
    cat = load_catalog()
    assert plan_types()
    assert len(products_in("medical")) >= 7  # +易衛您／智員善／大灣區門診
    assert len(products_in("critical_illness")) >= 7  # 全應援3 + 應援保2 + 緻尚保2 + 好易揀
    assert len(products_in("accident")) >= 2
    assert len(products_in("life")) >= 3  # 承譽／自主保／享悅人生
    assert len(products_in("saving")) >= 3  # 盈聚／盈歲悅／智盈匯聚
    assert any("危疾" in n for n in missing_data_notes())
    # Drive-sourced highlights should be substantive
    fam = next(p for p in products_in("medical") if p["id"] == "vfamily")
    assert any("55" in h for h in fam["highlights"])
    assert len(fam["highlights"]) >= 6
    assert cat.get("source_note")
    assert get_product("medical", "gba_op")
    assert get_product("life", "chengyu_term")
    assert get_product("saving", "yingshuoyue")


def test_full_protection_medical_auto_premium():
    from tt_core.proposal import build_protection_proposal

    prop = build_protection_proposal(
        client_name="Mathilda",
        age=30,
        gender="女",
        occupation="行政",
        include_medical=True,
        include_ci=False,
        include_accident=False,
        medical_id="vbooster",
        medical_deductible=0,
    )
    assert prop["kind"] == "full_protection"
    assert len(prop["sections"]) == 1
    sec = prop["sections"][0]
    assert sec["category"] == "醫療保險"
    assert sec["premium_ok"] is True
    assert sec["premium_annual_hkd"] > 0
    assert prop["total_annual_hkd"] == sec["premium_annual_hkd"]
    assert not prop["gaps"]


def test_full_protection_ci_requires_manual_premium():
    from tt_core.proposal import build_protection_proposal

    prop = build_protection_proposal(
        client_name="Mathilda",
        age=30,
        gender="女",
        include_medical=False,
        include_ci=True,
        include_accident=False,
        ci_id="ci_advanced",
        ci_sa_usd=128000,
        ci_pay_term=20,
        ci_annual_hkd=0,
    )
    assert prop["sections"]
    assert prop["sections"][0]["premium_ok"] is False
    assert any("危疾" in g and "保費" in g for g in prop["gaps"])

    prop2 = build_protection_proposal(
        client_name="Mathilda",
        age=30,
        gender="女",
        include_medical=False,
        include_ci=True,
        include_accident=False,
        ci_id="ci_advanced",
        ci_sa_usd=128000,
        ci_pay_term=20,
        ci_annual_hkd=29238,
    )
    assert prop2["sections"][0]["premium_ok"] is True
    assert prop2["total_annual_hkd"] == 29238
    assert prop2["ready"] is True


def test_saving_proposal_yingju():
    from pathlib import Path

    from tt_core.proposal import build_saving_proposal
    from tt_core.yingju_proposal_parse import parse_yingju_illustration_pdf

    fixtures = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "yingju"
    parsed = parse_yingju_illustration_pdf(fixtures / "yingju_12800_age31.pdf")
    prop = build_saving_proposal(
        client_name="Fai BB",
        age=35,
        gender="男",
        occupation="工程",
        saving_id="yingju5",
        annual_usd=12800,
        purpose="教育基金",
        illustration=parsed,
    )
    assert prop["kind"] == "saving"
    assert prop["ready"] is True
    assert prop["title"] == "教育基金計劃書"
    assert prop.get("skip_summary") is True
    sec = prop["sections"][0]
    assert "盈聚" in sec["product_name"]
    assert sec["premium_annual_hkd"] > 0
    assert sec.get("illustration")
    assert sec.get("visual") and len(sec["visual"].get("steps") or []) == 4
    assert sec["illustration"].get("year6_sv_usd") == 64000.0
    assert sec["illustration"].get("source") == "official_illustration"
    assert sec.get("angle_tagline") == "子女教育金規劃方案"


def test_life_and_manual_medical_and_hkd_saving():
    from tt_core.proposal import build_protection_proposal, build_saving_proposal

    prop = build_protection_proposal(
        client_name="Tim",
        age=40,
        gender="男",
        include_medical=True,
        include_ci=False,
        include_accident=False,
        include_life=True,
        medical_id="vsmartstaff",
        medical_level="智．升計劃",
        medical_annual_hkd=4800,
        life_id="chengyu_term",
        life_sa_hkd=2000000,
        life_pay_term=20,
        life_annual_hkd=12000,
    )
    assert len(prop["sections"]) == 2
    assert prop["sections"][0]["category"] == "醫療保險"
    assert prop["sections"][0]["premium_source"] == "manual"
    assert prop["sections"][1]["category"] == "人壽保險"
    assert prop["ready"] is True

    sav = build_saving_proposal(
        client_name="Tim",
        age=40,
        gender="男",
        saving_id="yingshuoyue",
        annual_hkd=60000,
        purpose="退休儲備",
    )
    assert sav["ready"] is True
    assert "HK$" in sav["sections"][0]["premium_display"]


def test_no_duplicate_premium_meta_and_rich_highlights():
    from tt_core.proposal import build_protection_proposal, get_product

    prop = build_protection_proposal(
        client_name="Tim",
        age=35,
        gender="男",
        include_medical=True,
        include_ci=True,
        include_accident=True,
        medical_id="vfamily",
        ci_id="ci_essential",
        ci_sa_usd=128000,
        ci_pay_term=20,
        ci_annual_hkd=30000,
        accident_id="life_accident_rider",
        accident_sa_hkd=800000,
        accident_annual_hkd=1208,
    )
    for sec in prop["sections"]:
        meta_keys = [k for k, _ in sec.get("meta_rows") or []]
        assert "保費" not in meta_keys
        assert "產品" not in meta_keys
        assert "參考來源" not in meta_keys
        assert "報價" not in meta_keys
        assert len(sec.get("highlights") or []) >= 5
    for row in prop["summary_rows"]:
        prem = str(row.get("年供保費") or "")
        assert "／月" not in prem
        assert "約" not in prem

    fam = get_product("medical", "vfamily")
    assert fam and len(fam.get("highlights") or []) >= 6
    # New CI lines from Drive leaflets are selectable
    assert get_product("critical_illness", "ci_zhishang_plus")
    assert get_product("critical_illness", "ci_easy")
    assert get_product("accident", "life_accident_rider")["short"] == "人身意外附約"

    # Q4 客戶優惠應掛上醫家保；首年 3 個月 → age35 5568 * 9/12
    med = prop["sections"][0]
    assert med.get("promo")
    assert "3 個月" in str(med["promo"].get("detail") or "")
    assert med["promo"].get("first_year_hkd") == 4176
    from tt_core.proposal import html_preview

    html = html_preview(prop)
    assert "參考來源" not in html
    assert "見客時以正式報價為準" not in html
    assert "保費折扣" in html


def test_short_summary_term_balances_parens():
    from tt_core.proposal_pdf import _short_summary_term

    assert (
        _short_summary_term("保證續保至 100 歲（實際年齡；以條款為準）")
        == "保證續保至 100 歲（實際年齡）"
    )
    assert (
        _short_summary_term("至 65 歲（下次生日年齡；以附約條款為準）")
        == "至 65 歲（下次生日年齡）"
    )
    assert _short_summary_term("供款 20 年") == "供款 20 年"


def test_html_and_whatsapp_and_pdf():
    from tt_core.proposal import (
        build_protection_proposal,
        html_preview,
        proposal_whatsapp,
    )
    from tt_core.proposal_pdf import build_proposal_pdf

    prop = build_protection_proposal(
        client_name="Mathilda",
        age=30,
        gender="女",
        include_medical=True,
        include_ci=True,
        include_accident=True,
        medical_id="vbooster",
        medical_deductible=0,
        ci_id="ci_advanced",
        ci_sa_usd=128000,
        ci_pay_term=20,
        ci_annual_hkd=29238,
        accident_id="life_accident_rider",
        accident_sa_hkd=800000,
        accident_annual_hkd=1188,
    )
    html = html_preview(prop)
    assert "Mathilda" in html
    assert "SUMMARY" in html
    assert "倍衛您" in html or "醫療" in html

    wa = proposal_whatsapp(prop)
    assert "Mathilda" in wa
    assert "危疾" in wa

    pdf = build_proposal_pdf(prop, agent="Tim")
    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 2000


def test_app_wires_proposal_tool():
    src = _app_src.app_source()
    assert "📋 計劃書" in src
    assert "def page_proposal" in src
    assert 'if "計劃書" in pick' in src


def test_veasy_auto_premium():
    from tt_core.proposal import build_protection_proposal, load_catalog

    load_catalog.cache_clear()
    prop = build_protection_proposal(
        client_name="Tim",
        age=30,
        gender="男",
        include_medical=True,
        include_ci=False,
        include_accident=False,
        medical_id="veasy",
        medical_level="標準",
    )
    assert prop["sections"][0]["premium_ok"] is True
    assert prop["sections"][0]["premium_annual_hkd"] == 5745
    assert prop["sections"][0]["premium_source"] == "table"
    assert not prop["gaps"]


def test_gba_op_auto_premium():
    from tt_core.proposal import build_protection_proposal, get_product, load_catalog

    load_catalog.cache_clear()
    gba = get_product("medical", "gba_op")
    assert gba and gba.get("premium_source") == "table"
    assert gba.get("finance_plan_id") == "gba_op"

    prop = build_protection_proposal(
        client_name="Tim",
        age=30,
        gender="男",
        include_medical=True,
        include_ci=False,
        include_accident=False,
        medical_id="gba_op",
        medical_level="計劃1",
    )
    assert prop["sections"][0]["premium_ok"] is True
    assert prop["sections"][0]["premium_annual_hkd"] == 2480
    assert prop["sections"][0]["premium_source"] == "table"
    assert not prop["gaps"]

    fam = build_protection_proposal(
        client_name="Tim",
        age=30,
        gender="女",
        include_medical=True,
        include_ci=False,
        include_accident=False,
        medical_id="gba_op",
        medical_level="家庭計劃A",
    )
    assert fam["sections"][0]["premium_annual_hkd"] == 4800

    # 家庭計劃唔適用細路 — 應提示缺口而唔亂報成人價
    kid = build_protection_proposal(
        client_name="Kid",
        age=10,
        gender="男",
        include_medical=True,
        include_ci=False,
        include_accident=False,
        medical_id="gba_op",
        medical_level="家庭計劃A",
    )
    assert kid["sections"][0]["premium_ok"] is False
    assert kid["gaps"]
