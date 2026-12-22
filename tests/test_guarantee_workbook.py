"""The Bank Guarantee Workbook's structure and data (spec excel-guarantee-workbook); the
figures themselves are checked in real Excel by test_guarantee_workbook_excel.py."""

from __future__ import annotations

import re
from datetime import date
from fractions import Fraction
from pathlib import Path

import pytest

from core import fee, guarantee, money, periods, points, tariffs
from core.guarantee_workbook import (FIRST_ROW, INPUTS, LAST_ROW, RESULTS, SHEET, build_guarantee_workbook,
                                     month_prices, period_lists, plain_note)

ROOT = Path(__file__).resolve().parents[1]
REAL_FILE = ROOT / "data" / "real" / "tariffs_real.xlsx"
TODAY = date(2026, 12, 22)


@pytest.fixture(scope="module")
def real():
    result = tariffs.load_tariffs(REAL_FILE)
    assert result.ok
    return result.table, points.build_catalog(result.table)


@pytest.fixture(scope="module")
def workbook(real):
    table, catalog = real
    return build_guarantee_workbook(table, catalog, "tariffs_real.xlsx", TODAY)


def test_one_visible_calculator_and_the_notes(workbook):
    visible = [ws.title for ws in workbook.worksheets if ws.sheet_state == "visible"]
    assert visible == [SHEET, "How TSOs calculate"]
    assert {ws.title for ws in workbook.worksheets if ws.sheet_state == "hidden"} == {
        "Lists", "Points", "MonthPrices", "DayTariffs"}
    assert workbook[SHEET].protection.sheet


def test_booking_rows_have_inputs_results_and_hidden_helpers(workbook):
    ws = workbook[SHEET]
    head = [ws.cell(FIRST_ROW - 1, c).value for c in range(1, len(INPUTS + RESULTS) + 1)]
    assert head == INPUTS + RESULTS
    for r in (FIRST_ROW, LAST_ROW):
        for c in range(1, len(INPUTS) + 1):
            assert not ws.cell(r, c).protection.locked  # the yellow cells
        assert str(ws.cell(r, len(INPUTS) + len(RESULTS)).value).startswith("=")
        assert str(ws.cell(r, 27).value).startswith("=")
    assert ws.column_dimensions["AA"].hidden
    assert ws.cell(LAST_ROW + 1, 1).value is None


def test_every_named_input_can_be_typed_in(workbook):
    """The protected sheet leaves the rate and "Deposit as of" cells open, like the booking inputs."""
    ws = workbook[SHEET]
    for name in ("in_rate_HUF", "in_rate_CZK", "in_gascade_year", "in_gascade_month"):
        cell = ws[workbook.defined_names[name].attr_text.split("!")[1].replace("$", "")]
        assert not cell.protection.locked, name
        assert cell.fill.fgColor.rgb.endswith("FFF2CC"), name


def test_rows_only_read_their_own_row(workbook):
    """A snapshot is a copy of the sheet, so a booking row must not reach into another row of it."""
    ws = workbook[SHEET]
    r = FIRST_ROW + 3
    for row in ws.iter_rows(min_row=r, max_row=r):
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("="):
                text = re.sub(r"'?[A-Za-z]+'?!\$?[A-Z]+\$?\d+(:\$?[A-Z]+\$?\d+)?", "", cell.value)  # other sheets
                for ref in re.findall(r"\$?[A-Z]{1,3}\$?(\d+)\b", text):
                    assert int(ref) == r, (cell.coordinate, cell.value)


def test_dropdowns(workbook):
    ws = workbook[SHEET]
    by_range = {str(dv.sqref): dv.formula1 for dv in ws.data_validations.dataValidation}
    assert by_range[f"A{FIRST_ROW}:A{LAST_ROW}"] == "lst_tso_name"
    assert "lst_tso_start" in by_range[f"B{FIRST_ROW}:B{LAST_ROW}"]
    assert by_range[f"C{FIRST_ROW}:C{LAST_ROW}"] == "lst_instrument"
    assert "lst_per_start" in by_range[f"D{FIRST_ROW}:D{LAST_ROW}"]
    assert by_range[f"G{FIRST_ROW}:G{LAST_ROW}"] == "lst_stage"
    lists = workbook["Lists"]
    tsos = list(guarantee.GUARANTEE_RULES)
    assert [lists.cell(r, 1).value for r in range(2, 2 + len(tsos))] == [points.tso_name(t) for t in tsos]
    assert lists.cell(2 + len(tsos), 1).value is None


def test_point_lists_follow_tab_3(workbook, real):
    _, catalog = real
    lists = workbook["Lists"]
    for r, tso in enumerate(guarantee.GUARANTEE_RULES, 2):
        start, count = lists.cell(r, 3).value, lists.cell(r, 4).value
        labels = [lists.cell(start + i, 10).value for i in range(count)]
        assert labels == [p.fee_label(catalog.capacity_type(p)) for p in catalog.singles_of(tso)]


def test_period_lists():
    lists = period_lists(2020, 2029)
    assert lists[fee.GAS_YEAR][0] == "2020/21" and lists[fee.GAS_YEAR][-1] == "2029/30"
    assert lists[fee.QUARTER][0] == "2020 Q1" and lists[fee.QUARTER][-1] == "2030 Q4"
    assert lists[fee.MONTH][0] == "2020-01" and lists[fee.MONTH][-1] == "2030-12"


@pytest.mark.parametrize("tso", list(guarantee.GUARANTEE_RULES))
def test_month_prices_are_the_fee_engines(real, tso):
    """Each stored month price, times the month's days, is what fee.calculate_fee charges for that month at
    1 kWh/d (before rounding): a month product with the month column, a quarter with its quarter column."""
    table, catalog = real
    for point in catalog.singles_of(tso):
        rows = {(y, m): rest for y, m, *rest in month_prices(table, point, date(2025, 10, 1), (2027, 9))}
        for (y, m), (gy_price, q_price, m_price, covered, missing) in rows.items():
            start, end = periods.month_first(y, m), periods.month_last(y, m)
            result = fee.calculate_fee(table, point, fee.MONTH, start, end, "1", "kWh/d")
            if isinstance(result, fee.FeeError):
                assert covered < (end - start).days + 1 and missing == result.day
                continue
            assert missing is None
            hours = 24 if result.unit == "kWh/h" else 1
            assert result.exact_total == m_price / hours
            q = periods.quarter_period(y, periods.quarter_of_month(m))
            quarter = fee.calculate_fee(table, point, fee.QUARTER, *q, "1", "kWh/d")
            if not isinstance(quarter, fee.FeeError) and not quarter.equal_months:
                months = [rows.get((s.year, s.month)) for s in periods.month_slices(*q)]
                if all(months):
                    days = [s.days for s in periods.month_slices(*q)]
                    assert quarter.exact_total == sum(p[1] * d for p, d in zip(months, days)) / sum(days) / hours


def test_macro_rows_match_the_layout():
    text = (ROOT / "tools" / "excel" / "guarantee_macros.bas").read_text()
    assert f"FIRST_ROW As Long = {FIRST_ROW}" in text
    assert f"LAST_ROW As Long = {LAST_ROW}" in text
    assert f"LAST_INPUT_COL As Long = {len(INPUTS)}" in text
    assert text.isascii()


def test_notes_are_plain_text():
    lines = plain_note(guarantee.EUSTREAM_NOTE)
    assert lines[0].startswith("How Eustream sets the financial guarantee")
    assert not any("**" in line for line in lines)


def test_build_script_writes_the_plain_workbook(tmp_path):
    import build_guarantee_workbook
    from openpyxl import load_workbook

    out = tmp_path / "guarantee.xlsx"
    assert build_guarantee_workbook.main([str(REAL_FILE), "--no-macros", "-o", str(out)]) == 0
    assert load_workbook(out).sheetnames[:2] == [SHEET, "How TSOs calculate"]


def test_build_script_stops_on_a_rejected_file(tmp_path):
    import build_guarantee_workbook

    bad = tmp_path / "not_tariffs.xlsx"
    bad.write_text("not a workbook")
    out = tmp_path / "guarantee.xlsx"
    assert build_guarantee_workbook.main([str(bad), "--no-macros", "-o", str(out)]) == 1
    assert not out.exists()
