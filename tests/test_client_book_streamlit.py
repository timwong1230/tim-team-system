"""Streamlit client-book page wiring — no Sheets network calls."""

from pathlib import Path

from tt_core.page_loader import PAGE_MODULES, combined_source


def test_page_module_listed():
    assert "client_book" in PAGE_MODULES


def test_app_routes_client_book():
    src = Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8")
    assert "🗂️ 在保客戶" in src
    assert 'elif "在保客戶" in menu:' in src
    assert "page_client_book" in src


def test_combined_source_includes_page():
    app = Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8")
    combined = combined_source(app)
    assert "def page_client_book" in combined
    assert "在保客戶" in combined
    assert "開啟救命紙 PDF" in combined
    page = Path(__file__).resolve().parents[1].joinpath("m2_pages/client_book.py").read_text(
        encoding="utf-8"
    )
    assert "book_pdf_ren_" in page
    assert "直接開啟救命紙" in page
    assert "Open in Preview" in page


def test_store_overview_empty(monkeypatch):
    import pandas as pd
    from tt_core import client_book_store as store

    monkeypatch.setattr(store, "people_df", lambda username=None: pd.DataFrame())
    monkeypatch.setattr(store, "covers_df", lambda username=None: pd.DataFrame())
    monkeypatch.setattr(store, "log_df", lambda username=None: pd.DataFrame())
    data = store.overview("Tim")
    assert data["summary"]["person_count"] == 0
    assert data["people"] == []
    assert data["reminders"]["birthdays"] == []


def test_store_person_detail_from_frames(monkeypatch):
    import pandas as pd
    from tt_core import client_book as book
    from tt_core import client_book_store as store

    parsed = book.parse_portal_csv(
        (Path(__file__).resolve().parents[1] / "templates" / "fwd_client_list_sample.csv").read_bytes()
    )
    person = parsed["people"][0]
    covers = [c for c in parsed["covers"] if c["person_key"] == person["person_key"]]
    people_rows = [{
        "username": "Tim", **{k: person.get(k) or "" for k in
                              ("person_key", "name_zh", "name_en", "gender", "dob", "phone", "email")},
    }]
    cover_rows = [{"username": "Tim", **c} for c in covers]
    monkeypatch.setattr(store, "people_df", lambda username=None: pd.DataFrame(people_rows))
    monkeypatch.setattr(store, "covers_df", lambda username=None: pd.DataFrame(cover_rows))
    detail = store.person_detail("Tim", person["person_key"])
    assert detail is not None
    assert detail["person"]["display_name"]
    assert detail["pillars"]
    assert detail["whatsapp"]["birthday"]["url"].startswith("https://wa.me/")
