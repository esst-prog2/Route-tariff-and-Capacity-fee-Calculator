"""Bank Guarantee Workbook: tab 3 as one Excel file, built from the tariff data.

`build_guarantee_workbook` returns an openpyxl workbook with formulas only; the
VBA module and its buttons (`tools/excel/guarantee_macros.bas`) are added in
Excel afterwards by `build_guarantee_workbook.py`, which saves it as `.xlsm`.

The visible `Calculator` sheet holds the booking list: one booking per row, its
inputs, its amounts and, in hidden columns to the right, every step of its
calculation. Each row only reads its own cells and the shared hidden data
sheets, so a copy of the sheet (what the "Save snapshot" button makes) is a
working calculator of its own.

Everything the app resolves in Python is resolved here and written as data: the
point catalog, each point's monthly prices (the price cell of the row valid on
each day, day-weighted within the month) and its day tariffs. Excel then only
looks up, splits the invoice into months and applies each TSO's rule."""

from __future__ import annotations

import re
from datetime import date, timedelta
from fractions import Fraction

from openpyxl import Workbook
from openpyxl.formatting.rule import Rule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import NumberFormat
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from . import fee, guarantee, money, periods
from .points import BULGARTRANSGAZ, ENTRY, EUSTREAM, EXIT, FGSZ, GASCADE, GCA, GTS, NET4GAS, Catalog, Point, tso_name
from .tariffs import HOURS_PER_UNIT, TariffTable
from .workbook import WorkbookError, stretches

SHEET = "Calculator"
FIRST_ROW = 25  # the first booking row
ROWS = 100  # booking rows on the Calculator sheet
LAST_ROW = FIRST_ROW + ROWS - 1
SLOTS = 12  # month slots: a gas year has 12 months
HELPER_COL = 27  # column AA: the first hidden helper column
GAS_YEARS_AHEAD = 3  # the period lists run to this many gas years after the build's
DASH = "–"
STAGE_MESSAGE = "Choose a stage from the list."
SHORT_NAMES = {EUSTREAM: "Eustream", GCA: "GCA", FGSZ: "FGSZ", NET4GAS: "NET4GAS", BULGARTRANSGAZ: "Bulgartransgaz",
               GASCADE: "GASCADE", GTS: "GTS"}  # snapshot sheet names: "<short name> 2026-12-22"
DAY_HINT = "Type the day as YYYY-MM-DD"

INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
HEAD_FILL = PatternFill("solid", fgColor="D9E1F2")
TOTAL_FILL = PatternFill("solid", fgColor="E2EFDA")
GREY = DifferentialStyle(fill=PatternFill("solid", bgColor="E7E6E6"), font=Font(color="A6A6A6"))
HEADER_FONT = Font(bold=True)
NOTE_FONT = Font(italic=True, color="595959")
MESSAGE_FONT = Font(bold=True, color="C55A11")
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
MONEY = "#,##0.00"
WHOLE = "#,##0"

# The visible columns of a booking row: inputs, then results.
INPUTS = ["TSO", "Network point", "Product", "Period", "Capacity", "Unit", "Stage", "Surcharge (%)",
          "CEGHIX (EUR/MWh)", "Bundled", "OTE index (EUR/MWh)", "CZK per EUR"]
RESULTS = ["Direction", "Currency", "Tariff (per unit, for the product)", "Capacity fee", "GfON fee",
           "Commodity / volume fee", "Capacity fee guarantee", "GfON fee guarantee",
           "Commodity / volume fee guarantee", "VAT", "Total guarantee", "Message"]
COL = {name: get_column_letter(i) for i, name in enumerate(INPUTS + RESULTS, 1)}
AMOUNT_COLUMNS = RESULTS[3:11]  # Capacity fee .. Total guarantee
TOTAL_CURRENCIES = (money.EUR, money.HUF, money.CZK)
WIDTHS = {"TSO": 20, "Network point": 44, "Product": 10, "Period": 12, "Capacity": 13, "Unit": 8, "Stage": 17,
          "Surcharge (%)": 11, "CEGHIX (EUR/MWh)": 11, "Bundled": 9, "OTE index (EUR/MWh)": 11, "CZK per EUR": 10,
          "Direction": 9, "Currency": 9, "Tariff (per unit, for the product)": 14, "Message": 60}

# Help shown when an input cell is selected.
INPUT_HELP = {
    "TSO": "Choose the TSO.",
    "Network point": "Choose the network point; the list follows the TSO.",
    "Product": "Gas year, Quarter, Month or Day.",
    "Period": "Choose the period; the list follows the product. For a Day, type the day as YYYY-MM-DD.",
    "Capacity": "The booked capacity, a positive number.",
    "Unit": "kWh/h (blank means kWh/h) or kWh/d.",
    "Stage": "Eustream only: Capacity auction (capacity fee only) or Booked capacity (plus the GfON).",
    "Surcharge (%)": guarantee.SURCHARGE_NOTE,
    "CEGHIX (EUR/MWh)": "Eustream, booked capacity only. " + guarantee.CEGHIX_NOTE,
    "Bundled": "Bulgartransgaz only: Yes for bundled capacity (half of the auction premium counts).",
    "OTE index (EUR/MWh)": "NET4GAS exit points only. " + guarantee.OTE_NOTE,
    "CZK per EUR": "NET4GAS exit points only. " + guarantee.CZK_RATE_NOTE,
}


class _Names:
    def __init__(self, wb: Workbook):
        self.wb = wb

    def add(self, name: str, ref: str) -> str:
        self.wb.defined_names[name] = DefinedName(name, attr_text=ref)
        return name


def _abs(sheet: str, col: int, row: int, col2: int | None = None, row2: int | None = None) -> str:
    ref = f"'{sheet}'!${get_column_letter(col)}${row}"
    if col2 is not None:
        ref += f":${get_column_letter(col2)}${row2}"
    return ref


def _iso(expr: str) -> str:
    """Formula text for a date as YYYY-MM-DD, independent of the Excel language."""
    return f'YEAR({expr})&"-"&RIGHT("0"&MONTH({expr}),2)&"-"&RIGHT("0"&DAY({expr}),2)'


def _header(ws, headers: list[str]) -> None:
    for col, text in enumerate(headers, 1):
        ws.cell(1, col, text).font = HEADER_FONT


def _month_index(year: int, month: int) -> int:
    return year * 12 + month - 1


def plain_note(markdown: str) -> list[str]:
    """A TSO's guarantee note as plain paragraphs: no bold marks, bullets as "- "."""
    return [re.sub(r"\*\*(.+?)\*\*", r"\1", line).rstrip() for line in markdown.strip().splitlines() if line.strip()]


# --- data prepared in Python ------------------------------------------------------------------

def period_lists(first_gy: int, last_gy: int) -> dict[str, list[str]]:
    """The period labels each instrument offers, as on tab 3: gas years from the earliest tariff to
    `last_gy`, quarters and months of the calendar years from `first_gy` to `last_gy + 1`."""
    years = range(first_gy, last_gy + 2)
    return {
        fee.GAS_YEAR: [f"{y}/{str(y + 1)[-2:]}" for y in range(first_gy, last_gy + 1)],
        fee.QUARTER: [f"{y} Q{q}" for y in years for q in range(1, 5)],
        fee.MONTH: [f"{y}-{m:02d}" for y in years for m in range(1, 13)],
        fee.DAY: [DAY_HINT],
    }


def month_prices(table: TariffTable, point: Point, first: date, last_month: tuple[int, int]):
    """One row per month from `first`'s month to `last_month`: (year, month, gas year price, quarter price,
    month price, covered days, first day without a row or None). Each price is the month's own price as
    `fee.calculate_fee` works it out: the cell of the row valid on each day (rounded as the TSO bills it),
    day-weighted over the month; days without a row count as 0 and are reported as not covered."""
    decimals = fee.TARIFF_DECIMALS.get(point.tso)
    parts = stretches(table, point.key)

    def billed(value: Fraction) -> Fraction:
        return value if decimals is None else money.round_places(value, decimals)

    rows = []
    year, month = first.year, first.month
    while (year, month) <= last_month:
        start, end = periods.month_first(year, month), periods.month_last(year, month)
        days = periods.days_in_period(start, end)
        sums = [Fraction(0)] * 3
        covered = 0
        covered_days: list[tuple[date, date]] = []
        for p_first, p_last, row in parts:
            lo, hi = max(p_first, start), min(p_last, end)
            if lo > hi:
                continue
            overlap = periods.days_in_period(lo, hi)
            covered += overlap
            covered_days.append((lo, hi))
            cells = (row.year_price(), row.quarter_price(periods.quarter_of_month(month)), row.month_price(month))
            sums = [s + billed(c) * overlap for s, c in zip(sums, cells)]
        missing = None
        if covered < days:
            day = start
            for lo, hi in sorted(covered_days):
                if day < lo:
                    break
                day = max(day, hi + timedelta(days=1))
            missing = day
        rows.append((year, month, *(s / days for s in sums), covered, missing))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return rows


# --- the workbook -----------------------------------------------------------------------------

def build_guarantee_workbook(table: TariffTable, catalog: Catalog, source_name: str, today: date) -> Workbook:
    wb = Workbook()
    names = _Names(wb)
    calculator = wb.active
    calculator.title = SHEET
    notes = wb.create_sheet("How TSOs calculate")
    lists = wb.create_sheet("Lists")
    points_ws = wb.create_sheet("Points")
    months_ws = wb.create_sheet("MonthPrices")
    days_ws = wb.create_sheet("DayTariffs")

    tsos = list(guarantee.GUARANTEE_RULES)
    first_gy, last_gy = _write_points(table, catalog, tsos, today, points_ws, months_ws, days_ws, names)
    _write_lists(catalog, tsos, period_lists(first_gy, last_gy), first_gy, lists, names)
    _write_notes(notes, tsos)
    _write_calculator(calculator, names, tsos, source_name, today)

    for ws in (lists, points_ws, months_ws, days_ws):
        ws.sheet_state = "hidden"
    wb.active = 0
    return wb


def _write_points(table, catalog, tsos, today, points_ws, months_ws, days_ws, names) -> tuple[int, int]:
    """`Points` (one row per network point of the tab 3 TSOs), `MonthPrices` (each point's months, contiguous)
    and `DayTariffs` (each point's stretches with their day prices)."""
    _header(points_ws, ["Id", "TSO code", "TSO", "Direction", "Name", "Currency", "Unit", "First month row",
                        "First month index", "Months", "Message name"])
    _header(months_ws, ["Point id", "Month index", "Month", "Gas year price", "Quarter price", "Month price",
                        "Covered days", "First day without a tariff"])
    _header(days_ws, ["Point id", "First day", "Last day", *periods.DAY_COLUMNS])
    last_gy = periods.gas_year_start_year(today) + GAS_YEARS_AHEAD
    last_month = (last_gy + 1, 12)
    first_gy = None
    pid = 0
    month_row = 2
    day_row = 2
    for tso in tsos:
        for point in catalog.singles_of(tso):
            pid += 1
            parts = stretches(table, point.key)
            if not parts:
                raise WorkbookError(f"{point.tso_name} {point.cleaned_name} has no tariff rows.")
            earliest = table.earliest_valid_from(*point.key)
            gy = periods.gas_year_start_year(earliest)
            first_gy = gy if first_gy is None else min(first_gy, gy)
            rows = month_prices(table, point, parts[0][0], last_month)
            unit = parts[0][2].unit
            values = [pid, point.tso, point.tso_name, point.direction, point.cleaned_name, parts[0][2].currency,
                      unit, month_row - 1, _month_index(rows[0][0], rows[0][1]), len(rows),
                      f"{point.tso_name} {point.cleaned_name}"]
            for col, value in enumerate(values, 1):
                points_ws.cell(pid + 1, col, value)
            for year, month, gy_price, q_price, m_price, covered, missing in rows:
                cells = [pid, _month_index(year, month), f"{year}-{month:02d}", float(gy_price), float(q_price),
                         float(m_price), covered, missing]
                for col, value in enumerate(cells, 1):
                    cell = months_ws.cell(month_row, col, value)
                    if isinstance(value, date):
                        cell.number_format = "yyyy-mm-dd"
                month_row += 1
            decimals = fee.TARIFF_DECIMALS.get(point.tso)
            for first, last, row in parts:
                prices = [row.day_price(m) for m in range(1, 13)]
                if decimals is not None:
                    prices = [money.round_places(p, decimals) for p in prices]
                for col, value in enumerate([pid, first, last, *(float(p) for p in prices)], 1):
                    cell = days_ws.cell(day_row, col, value)
                    if isinstance(value, date):
                        cell.number_format = "yyyy-mm-dd"
                day_row += 1
    for col, name in enumerate(["pt_id", "pt_tso", "pt_tso_name", "pt_direction", "pt_name", "pt_currency",
                                "pt_unit", "pt_mrow", "pt_mfirst", "pt_mcount", "pt_msgname"], 1):
        names.add(name, _abs(points_ws.title, col, 2, col, pid + 1))
    names.add("mp_prices", _abs(months_ws.title, 4, 2, 6, month_row - 1))
    names.add("mp_cov", _abs(months_ws.title, 7, 2, 7, month_row - 1))
    names.add("mp_miss", _abs(months_ws.title, 8, 2, 8, month_row - 1))
    names.add("dt_pid", _abs(days_ws.title, 1, 2, 1, day_row - 1))
    names.add("dt_first", _abs(days_ws.title, 2, 2, 2, day_row - 1))
    names.add("dt_last", _abs(days_ws.title, 3, 2, 3, day_row - 1))
    names.add("dt_prices", _abs(days_ws.title, 4, 2, 15, day_row - 1))
    return first_gy, last_gy


def _write_lists(catalog, tsos, period_labels, first_gy, ws, names) -> None:
    """Dropdown lists. Column J holds every point label, one block per TSO (K: the point id);
    column R the period labels, one block per instrument."""
    _header(ws, ["TSO", "TSO code", "Points start", "Points count", "Short name", "Product", "Periods start",
                 "Periods count", "Unit", "Point label", "Point id", "Stage", "Bundled", "", "", "", "",
                 "Period"])
    row, pid = 2, 0
    for i, tso in enumerate(tsos, 2):
        start = row
        for point in catalog.singles_of(tso):
            pid += 1
            ws.cell(row, 10, point.fee_label(catalog.capacity_type(point)))
            ws.cell(row, 11, pid)
            row += 1
        for col, value in zip((1, 2, 3, 4, 5), (tso_name(tso), tso, start, row - start, SHORT_NAMES[tso])):
            ws.cell(i, col, value)
    last_tso = 1 + len(tsos)
    for col, name in zip((1, 2, 3, 4, 5), ("lst_tso_name", "lst_tso_code", "lst_tso_start", "lst_tso_count",
                                           "lst_tso_short")):
        names.add(name, _abs(ws.title, col, 2, col, last_tso))
    names.add("lst_label", _abs(ws.title, 10, 1, 10, row - 1))
    names.add("lst_id", _abs(ws.title, 11, 1, 11, row - 1))

    period_row = 2
    for i, instrument in enumerate(fee.INSTRUMENTS, 2):
        labels = period_labels[instrument]
        ws.cell(i, 6, fee.INSTRUMENT_LABELS[instrument])
        ws.cell(i, 7, period_row)
        ws.cell(i, 8, len(labels))
        for label in labels:
            ws.cell(period_row, 18, label).number_format = "@"
            period_row += 1
    last_inst = 1 + len(fee.INSTRUMENTS)
    names.add("lst_instrument", _abs(ws.title, 6, 2, 6, last_inst))
    names.add("lst_per_start", _abs(ws.title, 7, 2, 7, last_inst))
    names.add("lst_per_count", _abs(ws.title, 8, 2, 8, last_inst))
    names.add("lst_first_gy", _abs(ws.title, 19, 2))
    ws.cell(1, 19, "First gas year").font = HEADER_FONT
    ws.cell(2, 19, first_gy)

    for i, unit in enumerate(fee.CAPACITY_UNITS, 2):
        ws.cell(i, 9, unit)
    names.add("lst_unit", _abs(ws.title, 9, 2, 9, 1 + len(fee.CAPACITY_UNITS)))
    for i, stage in enumerate(guarantee.STAGES, 2):
        ws.cell(i, 12, stage)
    names.add("lst_stage", _abs(ws.title, 12, 2, 12, 1 + len(guarantee.STAGES)))
    for i, answer in enumerate(("No", "Yes"), 2):
        ws.cell(i, 13, answer)
    names.add("lst_yesno", _abs(ws.title, 13, 2, 13, 3))


def _write_notes(ws, tsos) -> None:
    ws.column_dimensions["A"].width = 150
    ws["A1"] = "How each TSO calculates the financial guarantee"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = "The same descriptions as on tab 3 of the app. The guarantees on the Calculator sheet follow them."
    ws["A2"].font = NOTE_FONT
    row = 4
    for tso in tsos:
        ws.cell(row, 1, tso_name(tso)).font = Font(bold=True, size=12, color="1F4E78")
        row += 1
        for i, line in enumerate(plain_note(guarantee.GUARANTEE_NOTES[tso])):
            cell = ws.cell(row, 1, line)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if i == 0:
                cell.font = HEADER_FONT
            row += 1
        row += 1
    ws.cell(row, 1, guarantee.GASCADE_DEPOSIT_NOTE).alignment = Alignment(wrap_text=True)
    ws.cell(row + 1, 1, guarantee.GTS_EXPOSURE_NOTE).alignment = Alignment(wrap_text=True)
    ws.cell(row + 2, 1, guarantee.GCA_DAY_NOTE).alignment = Alignment(wrap_text=True)
    ws.protection.sheet = True


# --- the booking rows -------------------------------------------------------------------------

class _Row:
    """The hidden helper cells of one booking row: scalars, then 12-wide month arrays."""

    SCALARS = [
        "used", "tso_row", "tso", "lstart", "lcount", "pos", "pid", "dir", "cur", "dec", "uhours", "mrow", "mfirst",
        "mcount", "inst", "ptext", "ppos", "pyear", "pq", "pm", "dy", "dm", "dd", "dparse", "day", "period_ok",
        "start", "end", "unit_ok", "cap_ok", "kwh_d", "nmonths", "pdays", "input_msg", "inputs_ok", "notariff",
        "firstmiss", "surch_ok", "surch", "staged", "stage_pos", "booked", "ceghix_ok", "n4exit", "ote_ok",
        "czk_ok", "bundled", "msg", "ok", "equal", "wsum0", "price", "exact0", "total0", "minor0", "wsum",
        "left1", "exact", "total", "minor", "asum", "w2sum", "left2", "two", "is_eu", "is_gca", "is_fgsz",
        "is_n4g", "is_bg", "is_gts", "gfon", "gfong", "comm", "commg", "capg", "vol", "volg", "fvat", "counted",
        "reserved", "bvat", "has_gfon", "has_comm", "has_capg", "has_gfong", "has_commg", "has_vat", "v_capg",
        "v_commg", "v_vat", "total_g", "has_total", "gca_day", "gts_gy",
    ]
    ARRAYS = ["present", "first", "last", "days", "mi", "off", "inr", "mprice", "cov", "miss", "w0", "w", "sh1",
              "fl1", "fr1", "rk1", "a", "w2", "sh2", "fl2", "fr2", "rk2", "b", "gm", "rate", "cm", "gb", "gmi"]

    def __init__(self):
        self.col: dict[str, int] = {}
        c = HELPER_COL
        for name in self.SCALARS:
            self.col[name] = c
            c += 1
        for name in self.ARRAYS:
            self.col[name] = c
            c += SLOTS
        self.last_col = c - 1

    def at(self, name: str, r: int, j: int | None = None) -> str:
        col = self.col[name] + (0 if j is None else j - 1)
        return f"${get_column_letter(col)}{r}"

    def rng(self, name: str, r: int, upto: int = SLOTS) -> str:
        first = get_column_letter(self.col[name])
        last = get_column_letter(self.col[name] + upto - 1)
        return f"${first}{r}:${last}{r}"

    def block(self, name: str) -> str:
        """The whole booking list's cells of one array, for SUMIFS over every month of every row."""
        first = get_column_letter(self.col[name])
        last = get_column_letter(self.col[name] + SLOTS - 1)
        return f"${first}${FIRST_ROW}:${last}${LAST_ROW}"

    def column(self, name: str) -> str:
        letter = get_column_letter(self.col[name])
        return f"${letter}${FIRST_ROW}:${letter}${LAST_ROW}"


def _code_test(wanted) -> str:
    """Formula text: the row's TSO is one of `wanted`."""
    return "OR(" + ",".join(f'{{tso}}="{t}"' for t in wanted) + ")" if len(wanted) > 1 else f'{{tso}}="{wanted[0]}"'


def _row_formulas(h: _Row, r: int) -> dict[tuple[str, int | None], str]:
    """Every helper cell of booking row `r`, by (name, slot)."""
    inp = {name: f"${COL[name]}{r}" for name in INPUTS}
    T, P, Pr, D, E, F, G, H, I, J, K, L = (inp[n] for n in INPUTS)

    def f(text: str) -> str:
        """Fill {name} with the cell of that scalar on this row."""
        return "=" + re.sub(r"\{(\w+)\}", lambda m: h.at(m.group(1), r), text)

    eq_gy = [t for t, inst in fee.EQUAL_MONTH_INSTRUMENTS.items() if fee.GAS_YEAR in inst]
    eq_q = [t for t, inst in fee.EQUAL_MONTH_INSTRUMENTS.items() if fee.QUARTER in inst]
    zero_dec = [c for c, d in money.CURRENCY_DECIMALS.items() if d == 0]
    rng = lambda name, upto=SLOTS: h.rng(name, r, upto)

    s: dict[str, str] = {
        "used": f"COUNTA({T}:{L})>0",
        "tso_row": f"IFERROR(MATCH({T},lst_tso_name,0),0)",
        "tso": 'IF({tso_row}>0,INDEX(lst_tso_code,{tso_row}),"")',
        "lstart": "IF({tso_row}>0,INDEX(lst_tso_start,{tso_row}),1)",
        "lcount": "IF({tso_row}>0,INDEX(lst_tso_count,{tso_row}),1)",
        "pos": f"IF({{tso_row}}>0,IFERROR(MATCH({P},OFFSET(Lists!$J$1,{{lstart}}-1,0,MAX(1,{{lcount}}),1),0),0),0)",
        "pid": "IF({pos}>0,INDEX(lst_id,{lstart}+{pos}-1),0)",
        "dir": 'IF({pid}>0,INDEX(pt_direction,{pid}),"")',
        "cur": 'IF({pid}>0,INDEX(pt_currency,{pid}),"")',
        "dec": "IF(OR(" + ",".join(f'{{cur}}="{c}"' for c in zero_dec) + "),0,2)",
        "uhours": 'IF({pid}>0,IF(INDEX(pt_unit,{pid})="kWh/d",1,24),24)',
        "mrow": "IF({pid}>0,INDEX(pt_mrow,{pid}),1)",
        "mfirst": "IF({pid}>0,INDEX(pt_mfirst,{pid}),0)",
        "mcount": "IF({pid}>0,INDEX(pt_mcount,{pid}),0)",
        "inst": f"IFERROR(MATCH({Pr},lst_instrument,0),0)",
        "ptext": f'TRIM({D}&"")',
        "ppos": ("IF(AND({inst}>=1,{inst}<=3),IFERROR(MATCH({ptext},OFFSET(Lists!$R$1,"
                 "INDEX(lst_per_start,{inst})-1,0,INDEX(lst_per_count,{inst}),1),0),0),0)"),
        "pyear": ("IF({ppos}=0,0,lst_first_gy+IF({inst}=1,{ppos}-1,IF({inst}=2,INT(({ppos}-1)/4),"
                  "INT(({ppos}-1)/12))))"),
        "pq": "MOD({ppos}-1,4)+1",
        "pm": "MOD({ppos}-1,12)+1",
        # A day typed as text YYYY-MM-DD (the Period column is text), or entered as a date.
        "dy": 'IFERROR(IF(AND(LEN({ptext})=10,MID({ptext},5,1)="-",MID({ptext},8,1)="-"),VALUE(LEFT({ptext},4)),0),0)',
        "dm": "IFERROR(VALUE(MID({ptext},6,2)),0)",
        "dd": "IFERROR(VALUE(MID({ptext},9,2)),0)",
        "dparse": ('IF(AND({dy}>=2000,{dy}<=2100,{dm}>=1,{dm}<=12,{dd}>=1),'
                   'IF(DAY(DATE({dy},{dm},{dd}))={dd},DATE({dy},{dm},{dd}),""),"")'),
        "day": (f'IF({{inst}}<>4,"",IF(ISNUMBER({D}),IF(AND({D}>=36526,{D}<73416),INT({D}),""),{{dparse}}))'),
        "period_ok": "IF({inst}=4,ISNUMBER({day}),{ppos}>0)",
        "start": ('IF(NOT({period_ok}),"",CHOOSE({inst},DATE({pyear},10,1),DATE({pyear},3*{pq}-2,1),'
                  'DATE({pyear},{pm},1),{day}))'),
        "end": ('IF(NOT({period_ok}),"",CHOOSE({inst},DATE({pyear}+1,9,30),DATE({pyear},3*{pq}+1,0),'
                'DATE({pyear},{pm}+1,0),{day}))'),
        "unit_ok": f'OR({F}="",{F}="kWh/h",{F}="kWh/d")',
        "cap_ok": f"AND(ISNUMBER({E}),N({E})>0)",
        "kwh_d": f'IF({{cap_ok}},{E}*IF({F}="kWh/d",1,24),0)',
        "nmonths": "IF({period_ok},(YEAR({end})-YEAR({start}))*12+MONTH({end})-MONTH({start})+1,0)",
        "pdays": "IF({period_ok},{end}-{start}+1,0)",
        "input_msg": ('IF(NOT({used}),"",IF({tso_row}=0,"Choose a TSO from the list.",'
                      'IF({pos}=0,"Choose a network point from the list.",'
                      'IF({inst}=0,"Choose a product from the list.",'
                      'IF(NOT({period_ok}),IF({inst}=4,"Type the day as YYYY-MM-DD.","Choose a period from the list."),'
                      'IF(NOT({unit_ok}),"Choose a unit from the list.",'
                      f'IF(NOT({{cap_ok}}),"{fee.CAPACITY_MESSAGE}","")))))))'),
        "inputs_ok": 'AND({used},{input_msg}="")',
        "notariff": f"AND({{inputs_ok}},SUM({rng('cov')})<{{pdays}})",
        "firstmiss": f'IF({{notariff}},MIN({rng("miss")}),"")',
        "surch_ok": f"OR(ISBLANK({H}),AND(ISNUMBER({H}),N({H})>=0))",
        "surch": f"IF(ISNUMBER({H}),N({H}),0)",
        "staged": f'{{tso}}="{EUSTREAM}"',
        "stage_pos": f"IFERROR(MATCH({G},lst_stage,0),0)",
        "booked": f"AND({{staged}},{{stage_pos}}={guarantee.STAGES.index(guarantee.BOOKED) + 1})",
        "ceghix_ok": f"AND(ISNUMBER({I}),N({I})>0)",
        "n4exit": f'AND({{tso}}="{NET4GAS}",{{dir}}="{EXIT}")',
        "ote_ok": f"AND(ISNUMBER({K}),N({K})>0)",
        "czk_ok": f"AND(ISNUMBER({L}),N({L})>0)",
        "bundled": f'AND({{tso}}="{BULGARTRANSGAZ}",{J}="Yes")',
        "msg": ('IF({input_msg}<>"",{input_msg},'
                'IF({notariff},"No tariff exists for "&INDEX(pt_msgname,{pid})&" on "&' + _iso("{firstmiss}") + '&".",'
                f'IF(NOT({{surch_ok}}),"{guarantee.SURCHARGE_MESSAGE}",'
                f'IF(AND({{staged}},{{stage_pos}}=0),"{STAGE_MESSAGE}",'
                f'IF(AND({{booked}},NOT({{ceghix_ok}})),"{guarantee.CEGHIX_MESSAGE}",'
                f'IF(AND({{n4exit}},NOT({{ote_ok}})),"{guarantee.OTE_MESSAGE}",'
                f'IF(AND({{n4exit}},NOT({{czk_ok}})),"{guarantee.CZK_RATE_MESSAGE}","")))))))'),
        "ok": 'AND({used},{msg}="")',
        # The capacity fee and its monthly invoice, as fee.calculate_fee.
        "equal": ("AND({ok},OR(AND({inst}=1," + _code_test(eq_gy) + "),AND({inst}=2,"
                  + _code_test(eq_q) + ")))"),
        "wsum0": f"SUM({rng('w0')})",
        "price": f"IF(NOT({{ok}}),0,IF({{equal}},SUM({rng('mprice')})/{{nmonths}},{{wsum0}}/{{pdays}}))",
        "exact0": "{kwh_d}*{price}/{uhours}",
        "total0": "ROUND(ROUND({exact0},{dec}+6),{dec})",
        "minor0": "ROUND({total0}*10^{dec},0)",
        "wsum": "IF({wsum0}=0,{pdays},{wsum0})",
        "left1": f"{{minor0}}-SUM({rng('fl1')})",
        # The auction surcharge, as guarantee.with_surcharge: the invoice split again by the amounts without it.
        "exact": "{exact0}*(1+{surch}/100)",
        "total": "ROUND(ROUND({exact},{dec}+6),{dec})",
        "minor": "ROUND({total}*10^{dec},0)",
        "asum": f"SUM({rng('a')})",
        "w2sum": "IF({asum}=0,{pdays},{asum})",
        "left2": f"{{minor}}-SUM({rng('fl2')})",
        "two": "OR({inst}=1,{inst}=2)",
        "is_eu": f'AND({{ok}},{{tso}}="{EUSTREAM}")',
        "is_gca": f'AND({{ok}},{{tso}}="{GCA}")',
        "is_fgsz": f'AND({{ok}},{{tso}}="{FGSZ}")',
        "is_n4g": f'AND({{ok}},{{tso}}="{NET4GAS}")',
        "is_bg": f'AND({{ok}},{{tso}}="{BULGARTRANSGAZ}")',
        "is_gts": f'AND({{ok}},{{tso}}="{GTS}")',
        # Eustream (7.6.2): two months' payment for a gas year or quarter, the whole payment otherwise; the GfON
        # once booked. Amounts in minor units (cents).
        "gfon": f"IF(AND({{is_eu}},{{booked}}),ROUND(ROUND(SUM({rng('gm')})*10^{{dec}},6),0),0)",
        "gfong": (f"IF(AND({{is_eu}},{{booked}}),IF({{two}},ROUND(ROUND((LARGE({rng('gm')},1)+LARGE({rng('gm')},2))"
                  "*10^{dec},6),0),{gfon}),0)"),
        # GCA (IV.15): the first months' invoice lines and commodity charge; nothing for a day. FGSZ's volume fee
        # and NET4GAS's variable part share the commodity column.
        "comm": (f"IF({{is_gca}},ROUND(ROUND(SUM({rng('cm')})*10^{{dec}},6),0),"
                 "IF({is_fgsz},ROUND(ROUND({vol}*10^{dec},6),0),"
                 "IF(AND({is_n4g},{n4exit}),ROUND(ROUND({kwh_d}*{pdays}/1000*" + K + "*"
                 + _fraction(guarantee.NET4GAS_VARIABLE_FACTOR)
                 + "*" + L + "*10^{dec},6),0),0)))"),
        "commg": (f"IF(AND({{is_gca}},{{inst}}<>4),ROUND(ROUND(IF({{inst}}=1,SUM({rng('cm', 3)}),"
                  f"IF({{inst}}=2,SUM({rng('cm', 2)}),SUM({rng('cm')})))*10^{{dec}},6),0),0)"),
        "capg": (f"IF({{is_eu}},IF({{two}},LARGE({rng('b')},1)+LARGE({rng('b')},2),{{minor}}),"
                 f"IF({{is_gca}},IF({{inst}}=1,SUM({rng('b', 3)}),IF({{inst}}=2,SUM({rng('b', 2)}),SUM({rng('b')}))),"
                 "IF({is_fgsz},ROUND(ROUND({minor}*CHOOSE({inst},"
                 + ",".join(_fraction(guarantee.FGSZ_CAPACITY_SHARE[i]) for i in fee.INSTRUMENTS) + "),6),0),"
                 f"IF({{is_n4g}},MAX({rng('b')}),"
                 # GTS (Annex 1 B1.5): the dearest month times the months, at most 3.
                 f"IF({{is_gts}},MAX({rng('b')})*MIN({guarantee.GTS_MAX_MONTHS},{{nmonths}}),0)))))"),
        # FGSZ (7.5): the volume fee at exit points, times its share and k; VAT on both parts.
        "vol": f'IF(AND({{is_fgsz}},{{dir}}="{EXIT}"),{{kwh_d}}*{{pdays}}/1000*{_fraction(guarantee.FGSZ_VOLUME_FEE)},0)',
        "volg": ("IF({is_fgsz},ROUND(ROUND({vol}*CHOOSE({inst},"
                 + ",".join(_fraction(guarantee.FGSZ_VOLUME_SHARE[i]) for i in fee.INSTRUMENTS)
                 + f")*{_fraction(guarantee.FGSZ_K)}*10^{{dec}},6),0),0)"),
        "fvat": f"IF({{is_fgsz}},ROUND(ROUND(({{capg}}+{{volg}})*{_fraction(guarantee.FGSZ_VAT)},6),0),0)",
        # Bulgartransgaz (8.10-8.11): a share of the product's value (half the premium when bundled), plus VAT.
        "counted": "{exact0}*(1+{surch}/IF({bundled},200,100))",
        "reserved": ("IF({is_bg},ROUND(ROUND({counted}*CHOOSE({inst},"
                     + ",".join(_fraction(guarantee.BULGARTRANSGAZ_SHARE[i]) for i in fee.INSTRUMENTS)
                     + ")*10^{dec},6),0),0)"),
        "bvat": f"IF({{is_bg}},ROUND(ROUND({{reserved}}*{_fraction(guarantee.BULGARTRANSGAZ_VAT)},6),0),0)",
        # Which amounts the row has ("–" otherwise), as GuaranteeResult's None fields.
        "has_gfon": "AND({is_eu},{booked})",
        "has_comm": "OR({is_gca},{is_fgsz},{is_n4g})",
        "has_capg": "OR({is_eu},AND({is_gca},{inst}<>4),{is_fgsz},{is_n4g},{is_bg},{is_gts})",
        "has_gfong": "AND({is_eu},{booked})",
        "has_commg": "OR(AND({is_gca},{inst}<>4),{is_fgsz})",
        "has_vat": "OR({is_fgsz},{is_bg})",
        "v_capg": "IF({is_bg},{reserved},{capg})",
        "v_commg": "IF({is_fgsz},{volg},{commg})",
        "v_vat": "IF({is_fgsz},{fvat},{bvat})",
        "total_g": ("IF({has_capg},{v_capg},0)+IF({has_gfong},{gfong},0)+IF({has_commg},{v_commg},0)"
                    "+IF({has_vat},{v_vat},0)"),
        "has_total": "OR({has_capg},{has_gfong},{has_commg},{has_vat})",
        "gca_day": "AND({is_gca},{inst}=4)",
        # A GTS row's gas year (the year of the 1 October it falls after), for the exposure as of a month.
        "gts_gy": 'IF({is_gts},YEAR({start})-IF(MONTH({start})<10,1,0),"")',
    }
    assert list(s) == _Row.SCALARS, set(s) ^ set(_Row.SCALARS)

    cells: dict[tuple[str, int | None], str] = {(name, None): f(text) for name, text in s.items()}

    rates = guarantee.GCA_COMMODITY_RATES
    for j in range(1, SLOTS + 1):
        a = lambda name, k=j: h.at(name, r, k)
        before = lambda name: h.rng(name, r, j - 1)
        rate = "0"
        for valid_from, entry, exit_ in rates:
            rate = (f'IF({a("first")}>=DATE({valid_from.year},{valid_from.month},{valid_from.day}),'
                    f'IF({h.at("dir", r)}="{ENTRY}",{_fraction(entry)},{_fraction(exit_)}),{rate})')
        row = {
            "present": f"IF(AND({{inputs_ok}},{j}<={{nmonths}}),1,0)",
            "first": f"IF({a('present')}=1,MAX({{start}},DATE(YEAR({{start}}),MONTH({{start}})+{j - 1},1)),0)",
            "last": f"IF({a('present')}=1,MIN({{end}},DATE(YEAR({{start}}),MONTH({{start}})+{j},0)),0)",
            "days": f"IF({a('present')}=1,{a('last')}-{a('first')}+1,0)",
            "mi": f"IF({a('present')}=1,YEAR({a('first')})*12+MONTH({a('first')})-1,0)",
            "off": f"{a('mi')}-{{mfirst}}",
            "inr": f"AND({a('present')}=1,{{inst}}<>4,{a('off')}>=0,{a('off')}<{{mcount}})",
            "mprice": (f"IF({a('present')}=0,0,IF({{inst}}=4,SUMIFS(INDEX(dt_prices,0,MONTH({a('first')})),"
                       f'dt_pid,{{pid}},dt_first,"<="&{a("first")},dt_last,">="&{a("first")}),'
                       f"IF({a('inr')},INDEX(mp_prices,{{mrow}}+{a('off')},{{inst}}),0)))"),
            "cov": (f"IF({a('present')}=0,0,IF({{inst}}=4,IF(COUNTIFS(dt_pid,{{pid}},dt_first,\"<=\"&{a('first')},"
                    f"dt_last,\">=\"&{a('first')})>0,1,0),IF({a('inr')},INDEX(mp_cov,{{mrow}}+{a('off')}),0)))"),
            "miss": (f'IF(AND({a("present")}=1,{a("cov")}<{a("days")}),IF({{inst}}=4,{a("first")},'
                     f'IF({a("inr")},INDEX(mp_miss,{{mrow}}+{a("off")}),{a("first")})),"")'),
            "w0": f"IF({a('present')}=1,IF({{equal}},{a('mprice')},{a('mprice')}*{a('days')}),0)",
            "w": f"IF({{wsum0}}=0,{a('days')},{a('w0')})",
            "sh1": f"IF(AND({{ok}},{a('present')}=1),ROUND({{minor0}}*{a('w')}/{{wsum}},6),0)",
            "fl1": f"INT({a('sh1')})",
            "fr1": f"IF({a('present')}=1,ROUND({a('sh1')}-{a('fl1')},6),-1)",
            "rk1": _rank(h, r, j, "fr1"),
            "a": f"IF(AND({{ok}},{a('present')}=1),{a('fl1')}+IF({a('rk1')}<={{left1}},1,0),0)",
            "w2": f"IF({{asum}}=0,{a('days')},{a('a')})",
            "sh2": f"IF(AND({{ok}},{a('present')}=1),ROUND({{minor}}*{a('w2')}/{{w2sum}},6),0)",
            "fl2": f"INT({a('sh2')})",
            "fr2": f"IF({a('present')}=1,ROUND({a('sh2')}-{a('fl2')},6),-1)",
            "rk2": _rank(h, r, j, "fr2"),
            "b": f"IF(AND({{ok}},{a('present')}=1),{a('fl2')}+IF({a('rk2')}<={{left2}},1,0),0)",
            # Eustream's GfON per month: kWh/d x days / 1000 = MWh, x (CEGHIX + 1) x 0.85 / 100.
            "gm": (f"IF(AND({{is_eu}},{{booked}},{a('present')}=1),{{kwh_d}}*{a('days')}/1000*({I}+1)*"
                   f"{_fraction(Fraction(85, 100) / 100)},0)"),
            "rate": f"IF({a('present')}=1,{rate},0)",
            "cm": f"IF(AND({{is_gca}},{a('present')}=1),{{kwh_d}}*{a('days')}/1000*{a('rate')},0)",
            "gb": f'IF(AND({{ok}},{{tso}}="{GASCADE}",{a("present")}=1),{a("b")},0)',
            "gmi": f'IF({a("present")}=1,{a("mi")},"")',
        }
        assert list(row) == _Row.ARRAYS
        for name, text in row.items():
            cells[(name, j)] = f(text)
    return cells


def _rank(h: _Row, r: int, j: int, name: str) -> str:
    """Largest remainder order, as money.split_by_weights: larger fractions first, ties to the earlier month."""
    a = h.at(name, r, j)
    text = f"IF({h.at('present', r, j)}=1,1+SUMPRODUCT(({h.rng(name, r)}>{a})*1)"
    if j > 1:
        text += f"+SUMPRODUCT(({h.rng(name, r, j - 1)}={a})*1)"
    return text + ",0)"


def _fraction(value: Fraction) -> str:
    """An exact decimal for a formula (all the rule constants have finite decimals), or a quotient."""
    value = Fraction(value)
    text = money.format_exact(value) if _finite(value) else f"({value.numerator}/{value.denominator})"
    return text


def _finite(value: Fraction) -> bool:
    d = value.denominator
    for p in (2, 5):
        while d % p == 0:
            d //= p
    return d == 1


# --- the visible sheet ------------------------------------------------------------------------

def _write_calculator(ws, names: _Names, tsos, source_name: str, today: date) -> None:
    h = _Row()
    L = get_column_letter
    ws.sheet_view.zoomScale = 90
    ws.freeze_panes = "C1"
    for name, letter in COL.items():
        ws.column_dimensions[letter].width = WIDTHS.get(name, 14)
    for c in range(HELPER_COL, h.last_col + 1):
        ws.column_dimensions[L(c)].hidden = True
    ws.column_dimensions[L(HELPER_COL - 1)].width = 3

    ws["A1"] = "Bank Guarantee Calculator"
    ws["A1"].font = Font(bold=True, size=16)
    ws["A2"] = (f"Built from {source_name} on {today.isoformat()}. One booking per row: fill in the yellow cells "
                "(dropdowns), the amounts follow. Grey cells are not used for that row's TSO.")
    ws["A2"].font = NOTE_FONT
    ws["A3"] = ('"Save snapshot" copies the list into a new sheet per TSO, named "<TSO> <date>", which keeps '
                'calculating on its own. "Clear list" empties the yellow cells.')
    ws["A3"].font = NOTE_FONT

    # --- totals (above the list, so deleting booking rows in a snapshot leaves them in place) ---
    rows_of = lambda name: f"${COL[name]}${FIRST_ROW}:${COL[name]}${LAST_ROW}"
    ok_col, tso_col = h.column("ok"), h.column("tso")
    ws["A5"] = "Totals"
    ws["A5"].font = Font(bold=True, size=12)
    ws[f"{COL['Currency']}5"] = "Currency"
    for name in AMOUNT_COLUMNS:
        cell = ws[f"{COL[name]}5"]
        cell.value = name
    for cell in ws[f"{COL['Currency']}5:{COL['Total guarantee']}5"][0]:
        cell.font = HEADER_FONT
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        cell.border = BOX
    ws.row_dimensions[5].height = 45
    gascade_on = f'COUNTIFS({tso_col},"{GASCADE}",{ok_col},TRUE)>0'
    total_rows = {}
    for i, currency in enumerate(TOTAL_CURRENCIES):
        r = 6 + i
        total_rows[currency] = r
        present = f'COUNTIFS({rows_of("Currency")},"{currency}")>0'
        ws[f"A{r}"] = f'=IF({present},"Total {currency}","")'
        ws[f"{COL['Currency']}{r}"] = f'=IF({present},"{currency}","")'
        dec = money.CURRENCY_DECIMALS[currency]
        for name in AMOUNT_COLUMNS:
            sum_text = f'SUMIFS({rows_of(name)},{rows_of("Currency")},"{currency}")'
            if currency == money.EUR and name in ("Capacity fee guarantee", "Total guarantee"):
                sum_text += "+IF($D$16<>\"\",$D$16,0)"  # GASCADE's deposit, in EUR
                # GTS: not every GTS row, only those of the gas year in the exposure block ($P$18).
                sum_text += (f'-SUMIFS({rows_of(name)},{tso_col},"{GTS}",{ok_col},TRUE)'
                             "+IF($P$18<>\"\",$P$18,0)")
                present_here = f"OR({present},{gascade_on})"
            else:
                present_here = present
            cell = ws[f"{COL[name]}{r}"]
            cell.value = f'=IF({present_here},ROUND({sum_text},{dec}),"")'
            cell.number_format = WHOLE if dec == 0 else MONEY
            cell.fill = TOTAL_FILL
            cell.font = HEADER_FONT
            cell.border = BOX
    r_all = 6 + len(TOTAL_CURRENCIES)
    foreign = [c for c in TOTAL_CURRENCIES if c != money.EUR]
    rate_cell = {c: f"$B${r_all + 2 + i}" for i, c in enumerate(foreign)}
    any_row = f'COUNTIFS({ok_col},TRUE)>0'
    needs = {c: f'COUNTIFS({rows_of("Currency")},"{c}")>0' for c in foreign}
    rate_ok = {c: f"AND(ISNUMBER({rate_cell[c]}),N({rate_cell[c]})>0)" for c in foreign}
    all_ready = "AND(" + ",".join(f"OR(NOT({needs[c]}),{rate_ok[c]})" for c in foreign) + f",{any_row})"
    ws[f"A{r_all}"] = f'=IF({all_ready},"All in EUR","")'
    ws[f"{COL['Currency']}{r_all}"] = f'=IF({all_ready},"EUR","")'
    for name in AMOUNT_COLUMNS:
        parts = [f'N({COL[name]}{total_rows[money.EUR]})']
        parts += [f'IF({needs[c]},N({COL[name]}{total_rows[c]})/{rate_cell[c]},0)' for c in foreign]
        cell = ws[f"{COL[name]}{r_all}"]
        cell.value = f'=IF({all_ready},ROUND(ROUND({"+".join(parts)},8),2),"")'
        cell.number_format = MONEY
        cell.font = HEADER_FONT
        cell.border = BOX
    missing = "&".join(f'IF(AND({needs[c]},NOT({rate_ok[c]})),"Enter the {c} per EUR rate (a positive number) '
                       f'to see the totals in EUR. ","")' for c in foreign)
    ws[f"{COL['Capacity fee']}{r_all + 1}"] = f"=TRIM({missing})"
    ws[f"{COL['Capacity fee']}{r_all + 1}"].font = MESSAGE_FONT
    ws[f"A{r_all + 1}"] = "Exchange rates for the EUR total"
    ws[f"A{r_all + 1}"].font = HEADER_FONT
    for c in foreign:
        row = int(rate_cell[c].split("$")[-1])
        ws[f"A{row}"] = f"{c} per 1 EUR"
        _input_cell(ws[f"B{row}"])
        names.add(f"in_rate_{c}", f"'{SHEET}'!{rate_cell[c]}")
    for name, ref in (("out_total_row_EUR", 6), ("out_total_row_HUF", 7), ("out_total_row_CZK", 8)):
        names.add(name, f"'{SHEET}'!${COL['Capacity fee']}${ref}:${COL['Total guarantee']}${ref}")
    names.add("out_all_eur", f"'{SHEET}'!${COL['Capacity fee']}${r_all}:${COL['Total guarantee']}${r_all}")

    # --- GASCADE deposit ---
    g0 = 14
    ws[f"A{g0}"] = "GASCADE deposit (all GASCADE rows together, GTC 36.6)"
    ws[f"A{g0}"].font = Font(bold=True, size=12)
    ws[f"A{g0 + 1}"] = "Deposit as of: year"
    ws[f"B{g0 + 1}"] = "=YEAR(TODAY())"
    ws[f"C{g0 + 1}"] = "month"
    ws[f"D{g0 + 1}"] = "=MONTH(TODAY())"
    for cell in (f"B{g0 + 1}", f"D{g0 + 1}"):
        _input_cell(ws[cell])
    ws[f"E{g0 + 1}"] = "Starts on the current month; type a year and a month (1-12) to see another."
    ws[f"E{g0 + 1}"].font = NOTE_FONT
    now = f"($B${g0 + 1}*12+$D${g0 + 1}-1)"
    gb, gmi = h.block("gb"), h.block("gmi")
    count = f'COUNTIFS({gb},"<>0",{gmi},"<"&{now})'
    first = f'MAX(IF({count}=0,{now},_xlfn.MINIFS({gmi},{gb},"<>0",{gmi},"<"&{now})),{now}-12)'
    ws[f"F{g0 + 1}"] = f"={now}-{first}"  # months averaged in (a)
    ws[f"G{g0 + 1}"] = f'=SUMIFS({gb},{gmi},">="&{first},{gmi},"<"&{now})'  # their charges, in cents
    ws[f"A{g0 + 2}"] = "Deposit (EUR), the higher of (a) and (b)"
    ws[f"D{g0 + 2}"] = f'=IF({gascade_on},MAX(D{g0 + 3},D{g0 + 4}),"")'
    ws[f"A{g0 + 3}"] = "(a) Twice the average month, past 12 months"
    ws[f"D{g0 + 3}"] = f'=IF({gascade_on},IF(F{g0 + 1}>0,ROUND(ROUND(2*G{g0 + 1}/100/F{g0 + 1},8),2),0),"")'
    ws[f"E{g0 + 3}"] = (f'=IF({gascade_on},IF(F{g0 + 1}>0,"2 × "&FIXED(G{g0 + 1}/100,2)&" / "&F{g0 + 1},'
                        '"no GASCADE month before"),"")')
    ws[f"A{g0 + 4}"] = "(b) The two following months"
    ws[f"D{g0 + 4}"] = (f'=IF({gascade_on},(SUMIFS({gb},{gmi},{now}+1)+SUMIFS({gb},{gmi},{now}+2))/100,"")')
    ws[f"A{g0 + 5}"] = guarantee.GASCADE_DEPOSIT_NOTE
    ws[f"A{g0 + 5}"].font = NOTE_FONT
    for row in (g0 + 2, g0 + 3, g0 + 4):
        ws[f"D{row}"].number_format = MONEY
        ws[f"D{row}"].border = BOX
    ws[f"D{g0 + 2}"].font = HEADER_FONT
    ws[f"D{g0 + 2}"].fill = TOTAL_FILL
    for cell in (f"F{g0 + 1}", f"G{g0 + 1}"):
        ws[cell].font = Font(color="FFFFFF")  # helpers for (a), kept on the sheet so a copy keeps them
    assert g0 + 2 == 16  # the EUR total reads the deposit from $D$16
    for name, cell in (("in_gascade_year", f"B{g0 + 1}"), ("in_gascade_month", f"D{g0 + 1}"),
                       ("out_gascade_deposit", f"D{g0 + 2}"), ("out_gascade_a", f"D{g0 + 3}"),
                       ("out_gascade_b", f"D{g0 + 4}"), ("out_gascade_months", f"F{g0 + 1}"),
                       ("out_gascade_past", f"G{g0 + 1}")):
        names.add(name, f"'{SHEET}'!${cell[0]}${cell[1:]}")
    # --- GTS exposure, beside the GASCADE deposit: the GTS rows of one gas year ---
    gts_on = f'COUNTIFS({tso_col},"{GTS}",{ok_col},TRUE)>0'
    ws[f"M{g0}"] = "GTS exposure (the GTS rows of one gas year, Annex 1 B1.5)"
    ws[f"M{g0}"].font = Font(bold=True, size=12)
    ws[f"M{g0 + 1}"] = "Exposure as of: year"
    ws[f"P{g0 + 1}"] = "=YEAR(TODAY())"
    ws[f"Q{g0 + 1}"] = "month"
    ws[f"R{g0 + 1}"] = "=MONTH(TODAY())"
    for cell in (f"P{g0 + 1}", f"R{g0 + 1}"):
        _input_cell(ws[cell])
    gy = f"($P${g0 + 1}-IF($R${g0 + 1}<10,1,0))"
    gy_col = h.column("gts_gy")
    ws[f"M{g0 + 2}"] = "Gas year"
    ws[f"P{g0 + 2}"] = f'=IF({gts_on},{gy}&"/"&RIGHT({gy}+1,2),"")'
    ws[f"M{g0 + 3}"] = "GTS rows counted"
    ws[f"P{g0 + 3}"] = f'=IF({gts_on},COUNTIFS({gy_col},{gy}),"")'
    ws[f"M{g0 + 4}"] = "Exposure (EUR)"
    ws[f"P{g0 + 4}"] = f'=IF({gts_on},ROUND(SUMIFS({rows_of("Total guarantee")},{gy_col},{gy}),2),"")'
    ws[f"M{g0 + 5}"] = guarantee.GTS_EXPOSURE_NOTE
    ws[f"M{g0 + 5}"].font = NOTE_FONT
    for row in (g0 + 2, g0 + 3, g0 + 4):
        ws[f"P{row}"].border = BOX
        ws[f"P{row}"].alignment = Alignment(horizontal="right")
    ws[f"P{g0 + 4}"].number_format = MONEY
    ws[f"P{g0 + 4}"].font = HEADER_FONT
    ws[f"P{g0 + 4}"].fill = TOTAL_FILL
    assert g0 + 4 == 18  # the EUR total reads the exposure from $P$18
    for name, cell in (("in_gts_year", f"P{g0 + 1}"), ("in_gts_month", f"R{g0 + 1}"),
                       ("out_gts_gas_year", f"P{g0 + 2}"), ("out_gts_rows", f"P{g0 + 3}"),
                       ("out_gts_exposure", f"P{g0 + 4}")):
        names.add(name, f"'{SHEET}'!${cell[0]}${cell[1:]}")
    ws[f"A{g0 + 6}"] = (f'=IF(COUNTIFS({h.column("gca_day")},TRUE)>0,"{guarantee.GCA_DAY_NOTE}","")')
    ws[f"A{g0 + 6}"].font = NOTE_FONT

    # --- the booking list ---
    head = FIRST_ROW - 1
    ws[f"A{head - 1}"] = "Bookings"
    ws[f"A{head - 1}"].font = Font(bold=True, size=12)
    for name, letter in COL.items():
        cell = ws[f"{letter}{head}"]
        cell.value = name
        cell.font = HEADER_FONT
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        cell.border = BOX
    ws.row_dimensions[head].height = 45

    for r in range(FIRST_ROW, LAST_ROW + 1):
        for (name, j), text in _row_formulas(h, r).items():
            ws.cell(r, h.col[name] + (0 if j is None else j - 1), text)
        _write_results(ws, h, r)
        for name in INPUTS:
            _input_cell(ws[f"{COL[name]}{r}"])
        ws[f"{COL['Period']}{r}"].number_format = "@"  # keep "2026-10" and typed days as text

    _validations(ws)
    _greying(ws, h)
    names.add("in_rows", f"'{SHEET}'!$A${FIRST_ROW}:${COL['CZK per EUR']}${LAST_ROW}")
    names.add("out_rows", f"'{SHEET}'!${COL['Direction']}${FIRST_ROW}:${COL['Message']}${LAST_ROW}")

    whole = DifferentialStyle(numFmt=NumberFormat(numFmtId=3, formatCode=WHOLE))
    amounts = f"{COL['Capacity fee']}{FIRST_ROW}:{COL['Total guarantee']}{LAST_ROW}"
    ws.conditional_formatting.add(amounts, Rule(type="expression", dxf=whole,
                                                formula=[f'${COL["Currency"]}{FIRST_ROW}="HUF"']))
    ws.protection.sheet = True
    ws.print_area = f"A1:{COL['Message']}{LAST_ROW}"
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def _input_cell(cell) -> None:
    """A yellow cell the user types in: unlocked on the protected sheet."""
    cell.fill = INPUT_FILL
    cell.protection = Protection(locked=False)
    cell.border = BOX


def _write_results(ws, h: _Row, r: int) -> None:
    a = lambda name: h.at(name, r)
    show = lambda value, has: f'=IF(NOT({a("ok")}),"",IF({has},{value}/10^{a("dec")},"{DASH}"))'
    values = {
        "Direction": f'=IF({a("pid")}>0,INDEX(pt_direction,{a("pid")}),"")',
        "Currency": f'=IF({a("ok")},{a("cur")},"")',
        "Tariff (per unit, for the product)": f'=IF({a("ok")},{a("price")},"")',
        "Capacity fee": show(a("minor"), "TRUE"),
        "GfON fee": show(a("gfon"), a("has_gfon")),
        "Commodity / volume fee": show(a("comm"), a("has_comm")),
        "Capacity fee guarantee": show(a("v_capg"), a("has_capg")),
        "GfON fee guarantee": show(a("gfong"), a("has_gfong")),
        "Commodity / volume fee guarantee": show(a("v_commg"), a("has_commg")),
        "VAT": show(a("v_vat"), a("has_vat")),
        "Total guarantee": show(a("total_g"), a("has_total")),
        "Message": f'={a("msg")}',
    }
    for name, text in values.items():
        cell = ws[f"{COL[name]}{r}"]
        cell.value = text
        cell.border = BOX
        if name in AMOUNT_COLUMNS:
            cell.number_format = MONEY
            cell.alignment = Alignment(horizontal="right")
        if name == "Total guarantee":
            cell.font = HEADER_FONT
        if name == "Message":
            cell.font = MESSAGE_FONT
    ws[f"{COL['Tariff (per unit, for the product)']}{r}"].number_format = "#,##0.0000##"


def _validations(ws) -> None:
    rows = lambda name: f"{COL[name]}{FIRST_ROW}:{COL[name]}{LAST_ROW}"
    first = lambda name: f"${COL[name]}{FIRST_ROW}"

    def dv(name: str, formula: str, strict: bool = True) -> None:
        v = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=strict,
                           errorTitle="Not in the list", error="Choose a value from the dropdown list.",
                           showInputMessage=True, promptTitle=name[:32], prompt=INPUT_HELP[name][:255])
        ws.add_data_validation(v)
        v.add(rows(name))

    tso_match = f"MATCH({first('TSO')},lst_tso_name,0)"
    dv("TSO", "lst_tso_name")
    dv("Network point", f"OFFSET(Lists!$J$1,INDEX(lst_tso_start,{tso_match})-1,0,INDEX(lst_tso_count,{tso_match}),1)")
    dv("Product", "lst_instrument")
    inst_match = f"MATCH({first('Product')},lst_instrument,0)"
    # Not strict: a Day is typed, not chosen. A period that is not in the list gets a message in the row.
    dv("Period", f"OFFSET(Lists!$R$1,INDEX(lst_per_start,{inst_match})-1,0,INDEX(lst_per_count,{inst_match}),1)",
       strict=False)
    dv("Unit", "lst_unit")
    dv("Stage", "lst_stage")
    dv("Bundled", "lst_yesno")
    for name in ("Capacity", "Surcharge (%)", "CEGHIX (EUR/MWh)", "OTE index (EUR/MWh)", "CZK per EUR"):
        v = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                           showErrorMessage=True, errorTitle="Not a number", error="Enter a number of 0 or more.",
                           showInputMessage=True, promptTitle=name[:32], prompt=INPUT_HELP[name][:255])
        ws.add_data_validation(v)
        v.add(rows(name))


def _greying(ws, h: _Row) -> None:
    """Grey out the inputs a row's TSO does not use."""
    r = FIRST_ROW
    tso = h.at("tso", r)
    conditions = {
        "Stage": f'AND({tso}<>"",{tso}<>"{EUSTREAM}")',
        "CEGHIX (EUR/MWh)": f'AND({tso}<>"",NOT({h.at("booked", r)}))',
        "Bundled": f'AND({tso}<>"",{tso}<>"{BULGARTRANSGAZ}")',
        "OTE index (EUR/MWh)": f'AND({h.at("pid", r)}>0,NOT({h.at("n4exit", r)}))',
        "CZK per EUR": f'AND({h.at("pid", r)}>0,NOT({h.at("n4exit", r)}))',
    }
    for name, condition in conditions.items():
        ws.conditional_formatting.add(f"{COL[name]}{FIRST_ROW}:{COL[name]}{LAST_ROW}",
                                      Rule(type="expression", dxf=GREY, formula=[condition]))
