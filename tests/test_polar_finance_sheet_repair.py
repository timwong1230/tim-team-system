"""Finance workbook repair formulas + Chart restore (mocked gspread)."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

_ROOT = Path(__file__).resolve().parents[1]
_POLAR = _ROOT / "polar-order"
sys.path = [p for p in sys.path if Path(p).resolve() != _POLAR.resolve()]
sys.path.insert(0, str(_POLAR))
if "app" in sys.modules and not getattr(sys.modules["app"], "__path__", None):
    del sys.modules["app"]


def test_kpi_formulas_quote_pl_sheet_name():
    from app.sheets_sync import KPI_FORMULAS

    for cell in ("B4", "B5", "B7", "B8", "B9", "B10", "B12"):
        assert "'P&L_Monthly'" in KPI_FORMULAS[cell]
    assert "#NAME?" not in KPI_FORMULAS["B4"]
    assert KPI_FORMULAS["B4"].startswith("='P&L_Monthly'")


def test_helper_formulas_use_text_iso_keys():
    from app.sheets_sync import DAILY_SALES_HELPER_FORMULAS

    assert "SUMPRODUCT" in DAILY_SALES_HELPER_FORMULAS["Q6"]
    assert 'TEXT(Q4,"0000")' in DAILY_SALES_HELPER_FORMULAS["Q6"]
    assert "LEFT($A$5:$A$1000,7)" in DAILY_SALES_HELPER_FORMULAS["Q6"]
    assert "COUNTA" in DAILY_SALES_HELPER_FORMULAS["Q10"]


def test_chart_of_accounts_rows_cover_natures():
    from app.sheets_sync import CHART_OF_ACCOUNTS_ROWS

    natures = {row[1] for row in CHART_OF_ACCOUNTS_ROWS if row[0] and row[0][0].isdigit()}
    for need in (
        "Sales",
        "Wages",
        "Rent",
        "HSBC SA",
        "Partner cash in",
        "Loan",
        "Barry Smokiebear",
    ):
        assert need in natures
    loan = next(r for r in CHART_OF_ACCOUNTS_ROWS if r[1] == "Loan")
    assert loan[0] == "2000"
    assert loan[2] == "Expense"
    assert loan[3] == "Operating expenses"


def test_ensure_pl_expense_nature_uses_gspread6_insert_rows():
    from app.sheets_sync import ensure_pl_expense_nature

    pl = MagicMock()
    # No Barry yet; Total opex at 1-based row 36 (0-based index 35).
    labels = [""] * 40
    labels[22] = "Rent"
    labels[34] = "Claims recorded in Order (Daily_Sales)"
    labels[35] = "Total operating expenses"
    labels[37] = "Net profit / (loss)"
    pl.col_values.return_value = labels

    msg = ensure_pl_expense_nature(pl, "Barry Smokiebear")
    assert "added expense Barry Smokiebear at row 36" in msg
    pl.insert_rows.assert_called_once()
    args, kwargs = pl.insert_rows.call_args
    assert args[0][0][0] == "Barry Smokiebear"
    assert kwargs["row"] == 36
    assert kwargs["value_input_option"] == "USER_ENTERED"


def test_ensure_pl_expense_nature_skips_when_present():
    from app.sheets_sync import ensure_pl_expense_nature

    pl = MagicMock()
    pl.col_values.return_value = ["Rent", "Barry Smokiebear", "Total operating expenses"]
    msg = ensure_pl_expense_nature(pl, "Barry Smokiebear")
    assert msg == "P&L already has Barry Smokiebear"
    pl.insert_rows.assert_not_called()


def test_polar_loan_remaining_tracks_as_of_month():
    from app.sheets_sync import (
        POLAR_LOAN_SCHEDULE,
        polar_loan_outstanding,
        polar_loan_outstanding_formula,
        polar_loan_remaining,
    )

    assert len(POLAR_LOAN_SCHEDULE) == 3
    # Tim's Nov 2026 snapshot
    assert polar_loan_remaining(POLAR_LOAN_SCHEDULE[0], as_of_year=2026, as_of_month=11) == 33
    assert polar_loan_remaining(POLAR_LOAN_SCHEDULE[1], as_of_year=2026, as_of_month=11) == 31
    assert polar_loan_remaining(POLAR_LOAN_SCHEDULE[2], as_of_year=2026, as_of_month=11) == 68
    assert polar_loan_outstanding(
        POLAR_LOAN_SCHEDULE[0], as_of_year=2026, as_of_month=11
    ) == 384931.8
    # One month later → each loan drops 1 period
    assert polar_loan_remaining(POLAR_LOAN_SCHEDULE[0], as_of_year=2026, as_of_month=12) == 32
    assert polar_loan_remaining(POLAR_LOAN_SCHEDULE[1], as_of_year=2026, as_of_month=12) == 30
    assert polar_loan_remaining(POLAR_LOAN_SCHEDULE[2], as_of_year=2026, as_of_month=12) == 67
    # Past final month → 0
    assert polar_loan_remaining(POLAR_LOAN_SCHEDULE[1], as_of_year=2029, as_of_month=7) == 0
    f0 = polar_loan_outstanding_formula(POLAR_LOAN_SCHEDULE[0])
    assert f0.startswith("=MAX(0,(2029*12+8)-(YEAR($B$4)*12+MONTH($B$4)))*")
    assert "11664.6" in f0


def test_ensure_bs_loan_principal_writes_three_loans():
    from app.sheets_sync import (
        BS_LOAN_SECTION_LABEL,
        BS_LOAN_TOTAL_LABEL,
        ensure_bs_loan_principal,
        polar_loan_outstanding_formula,
        POLAR_LOAN_SCHEDULE,
    )

    bs = MagicMock()
    labels = [""] * 20
    labels[10] = "Total assets"
    labels[11] = "Loan principal (大數 — 黃色格人手填)"
    labels[12] = "Equity"
    bs.col_values.return_value = labels
    msg = ensure_bs_loan_principal(bs)
    assert "Polar loans ×3" in msg
    assert "remaining auto from As-of B4" in msg
    bs.insert_rows.assert_called_once()
    args, kwargs = bs.insert_rows.call_args
    assert len(args[0]) == 4  # need 5 block rows, gap was 1
    assert kwargs["row"] == 13
    bs.update.assert_called()
    update_args, update_kwargs = bs.update.call_args
    assert update_args[0] == "A12"
    block = update_args[1]
    assert block[0][0] == BS_LOAN_SECTION_LABEL
    assert "Loan 1 (…165)" in block[1][0]
    assert block[1][1] == polar_loan_outstanding_formula(POLAR_LOAN_SCHEDULE[0])
    assert "Loan 2 (…034)" in block[2][0]
    assert block[2][1] == polar_loan_outstanding_formula(POLAR_LOAN_SCHEDULE[1])
    assert "Loan 3 (…165)" in block[3][0]
    assert block[3][1] == polar_loan_outstanding_formula(POLAR_LOAN_SCHEDULE[2])
    assert block[4][0] == BS_LOAN_TOTAL_LABEL
    assert block[4][1] == "=SUM(B13:B15)"
    assert update_kwargs["value_input_option"] == "USER_ENTERED"


def test_repair_finance_workbook_updates_tabs():
    from app.sheets_sync import (
        CHART_OF_ACCOUNTS_ROWS,
        DAILY_SALES_HELPER_FORMULAS,
        KPI_FORMULAS,
        repair_finance_workbook,
    )

    ss = MagicMock()
    chart = MagicMock()
    daily = MagicMock()
    kpi = MagicMock()
    pl = MagicMock()
    bs = MagicMock()
    bank = MagicMock()
    setup = MagicMock()
    chart.get_all_values.return_value = []
    # P&L already includes Loan + Barry so ensure_pl is a no-op insert.
    pl_labels = [""] * 45
    pl_labels[22] = "Rent"
    pl_labels[34] = "Claims recorded in Order (Daily_Sales)"
    pl_labels[35] = "Loan"
    pl_labels[36] = "Barry Smokiebear"
    pl_labels[37] = "Total operating expenses"
    pl_labels[39] = "Net profit / (loss)"
    pl_labels[43] = "Total expenses / Net sales"
    pl_labels[44] = "Net margin"
    pl.col_values.return_value = pl_labels
    bs_labels = [""] * 25
    bs_labels[10] = "Total assets"
    bs_labels[11] = "Loan principal (大數 — 黃色格人手填)"
    bs_labels[12] = "Equity"
    bs.col_values.return_value = bs_labels
    ss.worksheet.side_effect = lambda title: {
        "Chart_of_Accounts": chart,
        "Daily_Sales": daily,
        "KPI": kpi,
        "P&L_Monthly": pl,
        "Balance_Sheet": bs,
        "Bank_Entries": bank,
        "Setup": setup,
    }[title]
    ss.title = "Polar Lounge — Finance"

    with patch("app.sheets_sync._open_spreadsheet", return_value=ss):
        with patch("app.sheets_sync._sheet_id", return_value="sheet123"):
            with patch(
                "app.sheets_sync.realign_bank_entries",
                return_value={"rows_kept": 0, "account_code_formulas": 0},
            ):
                result = repair_finance_workbook(
                    report_month=11, as_of=date(2026, 11, 4)
                )

    assert result["ok"] is True
    assert result["report_month"] == 11
    assert any("restored Chart_of_Accounts" in a for a in result["actions"])
    assert "fixed KPI formulas (quoted P&L_Monthly)" in result["actions"]
    assert any("P&L already has Loan" in a for a in result["actions"])
    assert any("P&L already has Barry Smokiebear" in a for a in result["actions"])
    assert any("Polar loans ×3" in a for a in result["actions"])

    chart.update.assert_any_call(
        "A1",
        [list(r) for r in CHART_OF_ACCOUNTS_ROWS],
        value_input_option="RAW",
    )
    daily.update.assert_any_call(
        "Q6",
        [[DAILY_SALES_HELPER_FORMULAS["Q6"]]],
        value_input_option="USER_ENTERED",
    )
    kpi.update.assert_any_call(
        "B4",
        [[KPI_FORMULAS["B4"]]],
        value_input_option="USER_ENTERED",
    )
    pl.update.assert_any_call("B5", [[11]], value_input_option="USER_ENTERED")
    pl.update.assert_any_call("B4", [[2026]], value_input_option="USER_ENTERED")
    daily.update.assert_any_call(
        "Q5",
        [["='P&L_Monthly'!B5"]],
        value_input_option="USER_ENTERED",
    )
    daily.update.assert_any_call(
        "Q4",
        [["='P&L_Monthly'!B4"]],
        value_input_option="USER_ENTERED",
    )
    assert pl.add_validation.call_count >= 2
    bs.update.assert_any_call(
        "B4", [["2026-11-04"]], value_input_option="USER_ENTERED"
    )
    daily.update.assert_any_call(
        "P11:AC50",
        [[""] * 14 for _ in range(40)],
        value_input_option="RAW",
    )
    assert "P&L_Monthly Year/Month dropdowns (pick, don't type)" in result["actions"]


def test_apply_year_month_dropdowns_lists():
    from gspread.utils import ValidationConditionType

    from app.sheets_sync import _apply_year_month_dropdowns

    pl = MagicMock()
    _apply_year_month_dropdowns(pl, year=2026, month=11)
    assert pl.add_validation.call_count == 2
    year_call, month_call = pl.add_validation.call_args_list
    assert year_call.args[0] == "B4"
    assert year_call.args[1] == ValidationConditionType.one_of_list
    assert "2026" in year_call.args[2]
    assert month_call.args[0] == "B5"
    assert month_call.args[2] == [str(m) for m in range(1, 13)]
    assert month_call.kwargs.get("showCustomUi") is True


def test_formula_runs_groups_vertical_formula_cells():
    from app.sheets_sync import formula_runs

    values = [
        ["Label", "=A1", ""],
        ["x", "=A2", "=B2"],
        ["y", "12", "=B3"],
        ["z", "=A4"],
    ]
    assert formula_runs(values) == [(0, 1, 1), (3, 3, 1), (1, 2, 2)]
    assert formula_runs([]) == []


def test_protect_formula_cells_replaces_old_locks_warning_only():
    import gspread

    from app.sheets_sync import LOCK_DESCRIPTION, protect_formula_cells

    ss = MagicMock()
    ss.fetch_sheet_metadata.return_value = {
        "sheets": [
            {
                "properties": {"sheetId": 1, "title": "KPI"},
                "protectedRanges": [
                    {"protectedRangeId": 77, "description": f"{LOCK_DESCRIPTION}: formula"},
                    {"protectedRangeId": 88, "description": "Tim's own lock"},
                ],
            }
        ]
    }
    daily = MagicMock(id=10)
    daily.get_values.return_value = [
        ["Daily Sales"], [""], [""], ["business_date", "Cash"], ["2026-12-09", 500, "", "=SUM(B5)"],
    ]
    daily.row_values.side_effect = lambda r: ["business_date"] if r == 4 else []
    kpi = MagicMock(id=1)
    kpi.get_values.return_value = [["KPI"], ["Sales", "='P&L_Monthly'!B10"], ["Net", "='P&L_Monthly'!B40"]]
    tabs = {"Daily_Sales": daily, "KPI": kpi}

    def worksheet(title):
        if title not in tabs:
            raise gspread.WorksheetNotFound(title)
        return tabs[title]

    ss.worksheet.side_effect = worksheet
    notes = protect_formula_cells(ss)

    reqs = ss.batch_update.call_args[0][0]["requests"]
    assert reqs[0] == {"deleteProtectedRange": {"protectedRangeId": 77}}
    assert not any(r.get("deleteProtectedRange", {}).get("protectedRangeId") == 88 for r in reqs)
    adds = [r["addProtectedRange"]["protectedRange"] for r in reqs if "addProtectedRange" in r]
    assert all(p["warningOnly"] is True for p in adds)
    ranges = [p["range"] for p in adds]
    assert {"sheetId": 10, "startRowIndex": 4, "endRowIndex": 5, "startColumnIndex": 3, "endColumnIndex": 4} in ranges
    assert {"sheetId": 10, "startRowIndex": 3, "startColumnIndex": 0, "endColumnIndex": 14} in ranges
    assert {"sheetId": 1, "startRowIndex": 1, "endRowIndex": 3, "startColumnIndex": 1, "endColumnIndex": 2} in ranges
    assert "replaced 1 old locks" in notes[0]
    assert "KPI: 1 formula ranges" in notes[0]
