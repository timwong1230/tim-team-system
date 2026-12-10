"""Quarterly offer PDF import → quarterly_offers rows → offer table + proposals."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tt_core import offer_import as oi  # noqa: E402
from tt_core.quarterly_offers import catalog_from_flat_items  # noqa: E402

SAMPLE = """2027 第一季客戶優惠
推廣期：2027年1月1日至3月31日
易衛您 首年 2 個月保費折扣
危疾全應援（所需全／更周全／摯齊全） 5年供：第2年 20%
大灣區智通行門診 第 2 年 1 個月保費折扣
"""


def test_heuristic_finds_known_products_and_banner():
    res = oi.parse_heuristic(SAMPLE, "customer")
    names = [i["product"] for i in res["items"]]
    assert res["banner"].startswith("推廣期：2027年1月1日")
    assert any("易衛您" in n for n in names)
    assert any("全應援" in n for n in names)
    assert any("大灣區" in n for n in names)
    easy = next(i for i in res["items"] if "易衛您" in i["product"])
    assert "首年 2 個月" in easy["offer"] and "全應援" not in easy["offer"]


def test_json_from_reply_handles_fences():
    raw = '```json\n{"banner": "x", "items": []}\n```'
    assert oi._json_from_reply(raw) == {"banner": "x", "items": []}


def test_parse_with_ai(monkeypatch):
    from tt_core import coach_tim as ct

    reply = {
        "banner": "推廣期至 3/31",
        "footnote": "",
        "items": [
            {"section": "醫療", "product": "易衛您", "offer": "首年 2 個月", "note": ""},
            {"section": "", "product": "", "offer": "ignored"},
        ],
    }
    monkeypatch.setattr(ct, "_secret_gemini_key", lambda: "k" * 30)
    monkeypatch.setattr(ct, "gemini_chat", lambda *a, **k: json.dumps(reply, ensure_ascii=False))
    res = oi.parse_with_ai(SAMPLE, "customer")
    assert res["method"] == "ai" and res["banner"] == "推廣期至 3/31"
    assert res["items"] == [{"section": "醫療", "product": "易衛您", "offer": "首年 2 個月", "note": ""}]


def test_parse_falls_back_when_ai_errors(monkeypatch):
    from tt_core import coach_tim as ct

    monkeypatch.setattr(ct, "llm_configured", lambda: True)
    monkeypatch.setattr(oi, "parse_with_ai", lambda *a: (_ for _ in ()).throw(RuntimeError("503")))
    res = oi.parse(SAMPLE, "customer")
    assert res["method"] == "heuristic" and res["ai_error"] == "503" and res["items"]


def test_merge_updates_matching_and_appends_new():
    existing = [
        {"section": "醫療", "product": "易衛您", "offer": "舊", "note": "n"},
        {"section": "危疾", "product": "危疾全應援（所需全／更周全／摯齊全）", "offer": "舊", "note": ""},
    ]
    parsed = [
        {"section": oi.IMPORT_SECTION, "product": "易衛您", "offer": "新", "note": ""},
        {"section": oi.IMPORT_SECTION, "product": "全新產品", "offer": "x", "note": ""},
    ]
    out = oi.merge(existing, parsed)
    assert out[0] == {"section": "醫療", "product": "易衛您", "offer": "新", "note": "n"}
    assert out[1]["offer"] == "舊"
    assert out[2]["product"] == "全新產品"


def test_catalog_groups_sections_and_overview_banner():
    items = [
        {"title": "推廣期／總覽", "detail": "推廣期至 3/31", "note": "以官方為準", "sort": 1},
        {"title": "易衛您", "detail": "首年 2 個月", "note": "", "section": "醫療", "sort": 2},
        {"title": "大灣區智通行門診", "detail": "第2年1個月", "note": "", "section": "醫療", "sort": 3},
        {"title": "危疾全應援", "detail": "20%", "note": "", "section": "危疾", "sort": 4},
    ]
    cat = catalog_from_flat_items(items, kind="customer")
    assert cat["banner"] == "推廣期至 3/31" and cat["footnote"] == "以官方為準"
    assert [s["title"] for s in cat["sections"]] == ["醫療", "危疾"]
    assert len(cat["sections"][0]["rows"]) == 2


def test_catalog_legacy_rows_unchanged():
    cat = catalog_from_flat_items([{"title": "A", "detail": "B", "note": "", "sort": 1}], kind="customer")
    assert cat["banner"].startswith("以下為 Leader 自訂項目")
    assert cat["sections"][0]["title"] == "自訂客戶優惠"


class FakeOffers:
    def __init__(self, rows):
        self.df = pd.DataFrame(rows, columns=["id", "quarter", "kind", "title", "detail", "note", "sort", "section"])
        self.next = 100

    def read(self, name, **_):
        return self.df.copy()

    def write(self, action, sheet, data=None, row_id=None):
        if action == "DELETE":
            self.df = self.df[self.df["id"].astype(str) != str(row_id)]
        elif action == "INSERT":
            self.next += 1
            self.df = pd.concat([self.df, pd.DataFrame([{"id": str(self.next), **data}])], ignore_index=True)
        return True


def test_save_replaces_quarter_rows_and_feeds_proposals(monkeypatch):
    import tt_core.data as data
    import tt_core.db as db
    from tt_core.proposal_offers import find_customer_offer

    sheet = FakeOffers(
        [
            ["1", "Q1", "customer", "舊項目", "x", "", "1", ""],
            ["2", "Q4", "customer", "保留", "y", "", "1", ""],
        ]
    )
    monkeypatch.setattr(db, "read_data", sheet.read)
    monkeypatch.setattr(db, "run_query_gs", sheet.write)
    monkeypatch.setattr(data, "read_data", sheet.read)

    res = oi.save(
        "Q1",
        "customer",
        [{"section": "醫療", "product": "易衛您", "offer": "首年 2 個月保費折扣", "note": ""}],
        banner="推廣期至 2027-03-31",
    )
    assert res == {"written": 2, "removed": 1, "synced": True}
    q1 = sheet.df[sheet.df["quarter"] == "Q1"]
    assert list(q1["title"]) == ["推廣期／總覽", "易衛您"]
    assert "保留" in set(sheet.df["title"])  # other quarters untouched

    promo = find_customer_offer("veasy", quarter="Q1", annual_hkd=12000)
    assert promo and promo["detail"] == "首年 2 個月保費折扣"
    assert promo["banner"] == "推廣期至 2027-03-31"


def test_offers_page_has_import():
    import _app_src

    src = _app_src.app_source()
    assert "_render_offer_pdf_import(choice, kind)" in src
