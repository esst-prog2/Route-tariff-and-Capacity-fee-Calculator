"""The Bank Guarantee Workbook recalculated in real Excel, compared figure by figure
with the app's `core.guarantee` for the same bookings (spec excel-guarantee-workbook,
"Checked against the app").

Runs only with `pytest -m excel` and only where Excel is installed (Windows, driven
through PowerShell COM by `guarantee_excel_check.ps1`). The workbook is built from
the real tariff file without its macros: the check covers the formulas."""

from __future__ import annotations

import functools
import json
import subprocess
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from pathlib import Path

import pytest

from core import fee, guarantee, money, periods, points, tariffs
from core.guarantee_workbook import AMOUNT_COLUMNS, DASH, INPUTS, RESULTS, ROWS, STAGE_MESSAGE, build_guarantee_workbook

from .test_workbook_excel import excel_installed

SCRIPT = Path(__file__).with_name("guarantee_excel_check.ps1")
TODAY = date(2026, 12, 22)
REAL_FILE = Path(__file__).resolve().parents[1] / "data" / "real" / "tariffs_real.xlsx"

pytestmark = [pytest.mark.excel, pytest.mark.skipif("not excel_installed()", reason="Excel is not installed")]


@functools.cache
def data():
    result = tariffs.load_tariffs(REAL_FILE)
    assert result.ok
    return result.table, points.build_catalog(result.table)


@pytest.fixture(scope="module")
def workbook_path(tmp_path_factory) -> Path:
    table, catalog = data()
    path = tmp_path_factory.mktemp("guarantee") / "bank_guarantee_calculator.xlsx"
    build_guarantee_workbook(table, catalog, "tariffs_real.xlsx", TODAY).save(path)
    return path


def run_excel(workbook: Path, batches: list[dict], tmp_path: Path) -> list[dict]:
    cases, results = tmp_path / "cases.json", tmp_path / "results.json"
    cases.write_text(json.dumps({"workbook": str(workbook), "batches": batches}), encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                    str(SCRIPT), str(cases), str(results)], check=True, timeout=1800, stdin=subprocess.DEVNULL)
    out = json.loads(results.read_text(encoding="utf-8"))["results"]
    for batch in out:  # one row comes back as a flat list
        if batch["rows"] and not isinstance(batch["rows"][0], list):
            batch["rows"] = [batch["rows"]]
    return out


# --- bookings and the app's figures for them --------------------------------------------------

@dataclass(frozen=True)
class Booking:
    point: points.Point
    instrument: str
    period: str  # as typed in the Period column
    capacity: object = 123456
    unit: str | None = None  # None: blank, which means kWh/h
    stage: str | None = None
    surcharge: object = None
    ceghix: object = None
    bundled: str | None = None
    ote: object = None
    czk_rate: object = None

    def row(self, catalog) -> list:
        return [self.point.tso_name, self.point.fee_label(catalog.capacity_type(self.point)),
                fee.INSTRUMENT_LABELS[self.instrument], self.period, self.capacity, self.unit, self.stage,
                self.surcharge, self.ceghix, self.bundled, self.ote, self.czk_rate]

    def period_dates(self) -> tuple[date, date]:
        p = self.period
        if self.instrument == fee.GAS_YEAR:
            return periods.gas_year_period(int(p[:4]))
        if self.instrument == fee.QUARTER:
            return periods.quarter_period(int(p[:4]), int(p[-1]))
        if self.instrument == fee.MONTH:
            y, m = int(p[:4]), int(p[5:7])
            return periods.month_first(y, m), periods.month_last(y, m)
        day = date.fromisoformat(p)
        return day, day

    def expected(self, table):
        text = lambda v: None if v is None else str(v)
        return guarantee.calculate_guarantee(
            table, self.point, self.instrument, *self.period_dates(), text(self.capacity), self.unit or "kWh/h",
            self.stage if self.point.tso in guarantee.STAGED_TSOS else None, text(self.ceghix), text(self.surcharge),
            text(self.ote), text(self.czk_rate), self.bundled == "Yes")


PERIODS = {
    fee.GAS_YEAR: ["2025/26", "2026/27", "2027/28"],
    fee.QUARTER: ["2026 Q4", "2027 Q2", "2027 Q3", "2026 Q1"],
    fee.MONTH: ["2027-01", "2026-05", "2026-12", "2027-02"],
    fee.DAY: ["2026-12-05", "2027-03-15", "2026-01-01"],
}


def all_bookings() -> list[Booking]:
    """Every point of the six TSOs with every instrument, varying the period, capacity, unit and each TSO's
    own inputs from one booking to the next."""
    table, catalog = data()
    bookings, k = [], 0
    for tso in guarantee.GUARANTEE_RULES:
        for point in catalog.singles_of(tso):
            for instrument in fee.INSTRUMENTS:
                for variant in range(2):
                    k += 1
                    period = PERIODS[instrument][k % len(PERIODS[instrument])]
                    extra = {}
                    if tso == points.EUSTREAM:
                        extra["stage"] = guarantee.STAGES[k % 2]
                        extra["ceghix"] = (30.5, 45.902, 105.388)[k % 3]
                    if tso == points.BULGARTRANSGAZ:
                        extra["bundled"] = ("Yes", "No", None)[k % 3]
                    if guarantee.asks_variable_inputs(point):
                        extra["ote"], extra["czk_rate"] = 107.705, (24.36, 25)[k % 2]
                    bookings.append(Booking(
                        point, instrument, period, capacity=(123456, 618000, 2462169.5, 20000)[k % 4],
                        unit=(None, "kWh/h", "kWh/d")[k % 3], surcharge=(None, 0, 11, 12.5, 53)[k % 5], **extra))
    return bookings


def expected_row(booking: Booking, table) -> dict:
    """The result columns as the workbook should show them."""
    result = booking.expected(table)
    if isinstance(result, fee.FeeError):
        return {"Message": result.message}
    places = money.CURRENCY_DECIMALS[result.currency]
    amounts = {"Capacity fee": result.capacity_fee, "GfON fee": result.gfon_fee,
               "Commodity / volume fee": result.commodity_fee,
               "Capacity fee guarantee": result.capacity_fee_guarantee,
               "GfON fee guarantee": result.gfon_fee_guarantee,
               "Commodity / volume fee guarantee": result.commodity_fee_guarantee, "VAT": result.vat,
               "Total guarantee": result.total_guarantee}
    row = {"Direction": booking.point.direction, "Currency": result.currency,
           "Tariff (per unit, for the product)": float(result.fee.price), "Message": ""}
    row |= {name: DASH if value is None else round(value / 10 ** places, places) for name, value in amounts.items()}
    return row


def compare(booking: Booking, got: list, table, catalog, problems: list[str]) -> None:
    got = dict(zip(RESULTS, got))
    want = expected_row(booking, table)
    for name, value in want.items():
        actual = got[name]
        if isinstance(value, float) and name.startswith("Tariff"):
            ok = isinstance(actual, (int, float)) and abs(actual - value) <= 1e-9 * max(1, abs(value))
        elif isinstance(value, float) or isinstance(value, int) and not isinstance(value, bool):
            ok = isinstance(actual, (int, float)) and round(actual, 2) == round(value, 2)
        else:
            ok = actual == value
        if not ok:
            problems.append(f"{booking.row(catalog)[:9]}: {name} is {actual!r}, the app gives {value!r}")


def run_bookings(bookings, workbook_path, tmp_path) -> list[str]:
    table, catalog = data()
    batches = [{"rows": [b.row(catalog) for b in bookings[i:i + ROWS]]} for i in range(0, len(bookings), ROWS)]
    out = run_excel(workbook_path, batches, tmp_path)
    problems: list[str] = []
    for i, batch in enumerate(out):
        for booking, got in zip(bookings[i * ROWS:(i + 1) * ROWS], batch["rows"]):
            compare(booking, got, table, catalog, problems)
    return problems


# --- the checks -------------------------------------------------------------------------------

def test_every_point_and_product_matches_the_app(workbook_path, tmp_path):
    bookings = all_bookings()
    assert len(bookings) > 400
    problems = run_bookings(bookings, workbook_path, tmp_path)
    assert not problems, f"{len(problems)} differences:\n" + "\n".join(problems[:40])


def point(tso, name, flow):
    _, catalog = data()
    return next(p for p in catalog.singles_of(tso) if p.name == name and p.flow == flow)


def test_messages_match_the_app(workbook_path, tmp_path):
    eu = point(points.EUSTREAM, "Balassagyarmat", "HU>SK")
    n4 = next(p for p in data()[1].singles_of(points.NET4GAS) if p.direction == points.EXIT)
    bookings = [
        Booking(eu, fee.GAS_YEAR, "2020/21", stage=guarantee.AUCTION),  # before the first tariff
        Booking(eu, fee.QUARTER, "2026 Q4", capacity=0, stage=guarantee.AUCTION),
        Booking(eu, fee.QUARTER, "2026 Q4", capacity=-5, stage=guarantee.AUCTION),
        Booking(eu, fee.QUARTER, "2026 Q4", stage=guarantee.BOOKED),  # no CEGHIX
        Booking(eu, fee.QUARTER, "2026 Q4", stage=guarantee.BOOKED, ceghix=0),
        Booking(eu, fee.QUARTER, "2026 Q4", stage=guarantee.AUCTION, surcharge=-1),
        Booking(n4, fee.MONTH, "2027-01"),  # no OTE index
        Booking(n4, fee.MONTH, "2027-01", ote=107.705),  # no CZK rate
        Booking(n4, fee.MONTH, "2027-01", ote=107.705, czk_rate=0),
    ]
    problems = run_bookings(bookings, workbook_path, tmp_path)
    assert not problems, "\n".join(problems)


def test_workbook_own_messages(workbook_path, tmp_path):
    table, catalog = data()
    eu = point(points.EUSTREAM, "Balassagyarmat", "HU>SK")
    label = eu.fee_label(catalog.capacity_type(eu))
    rows = [
        ["Nobody", label, "Quarter", "2026 Q4", 1000],
        ["Eustream", "Nowhere", "Quarter", "2026 Q4", 1000],
        ["Eustream", label, "Fortnight", "2026 Q4", 1000],
        ["Eustream", label, "Quarter", "2026 Q5", 1000],
        ["Eustream", label, "Day", "2026-02-30", 1000],
        ["Eustream", label, "Quarter", "2026 Q4", 1000, "MWh/h"],
        ["Eustream", label, "Quarter", "2026 Q4", 1000, None, None],
        ["Eustream", label, "Quarter", "2026 Q4", "lots", None, "Capacity auction"],
        [None, None, None, None, None, None, None, None, None, None, None, None],
    ]
    out = run_excel(workbook_path, [{"rows": rows}], tmp_path)[0]["rows"]
    messages = [dict(zip(RESULTS, r))["Message"] for r in out]
    assert messages == ["Choose a TSO from the list.", "Choose a network point from the list.",
                        "Choose a product from the list.", "Choose a period from the list.",
                        "Type the day as YYYY-MM-DD.", "Choose a unit from the list.", STAGE_MESSAGE,
                        fee.CAPACITY_MESSAGE, ""]
    assert all(dict(zip(RESULTS, r))["Capacity fee"] in ("", None) for r in out)


def test_gascade_deposit_matches_the_app(workbook_path, tmp_path):
    table, catalog = data()
    de_cz = point(points.GASCADE, "VIP Brandov-GASPOOL", "DE>CZ")
    lists = [
        [Booking(de_cz, fee.GAS_YEAR, "2026/27", capacity=200000), Booking(de_cz, fee.MONTH, "2027-01", capacity=450000)],
        [Booking(de_cz, fee.QUARTER, "2026 Q1", capacity=100000, surcharge=10),
         Booking(de_cz, fee.MONTH, "2025-11", capacity=50000), Booking(de_cz, fee.DAY, "2026-12-05", capacity=9000)],
    ]
    months = [(2026, 12), (2026, 9), (2027, 3), (2026, 2), (2025, 10)]
    batches, wanted = [], []
    for bookings in lists:
        fees = [b.expected(table).fee for b in bookings]
        for as_of in months:
            batches.append({"rows": [b.row(catalog) for b in bookings],
                            "names": {"in_gascade_year": as_of[0], "in_gascade_month": as_of[1]},
                            "read": ["out_gascade_deposit", "out_gascade_a", "out_gascade_b", "out_total_row_EUR"]})
            wanted.append(guarantee.gascade_deposit(fees, as_of))
    out = run_excel(workbook_path, batches, tmp_path)
    for got, deposit in zip(out, wanted):
        assert round(got["out_gascade_a"], 2) == deposit.twice_average / 100
        assert round(got["out_gascade_b"], 2) == deposit.next_two_months / 100
        assert round(got["out_gascade_deposit"], 2) == deposit.deposit / 100
        totals = dict(zip(AMOUNT_COLUMNS, got["out_total_row_EUR"][0]))
        assert round(totals["Capacity fee guarantee"], 2) == deposit.deposit / 100
        assert round(totals["Total guarantee"], 2) == deposit.deposit / 100
    assert out[0]["out_gascade_deposit"] == pytest.approx(585551.03)  # the 2026-12-21 log line's example



def test_gts_exposure_counts_one_gas_year_as_in_the_app(workbook_path, tmp_path):
    table, catalog = data()
    de_nl = point(points.GTS, "VIP TTF-THE-H", "DE>NL")
    nl_de = point(points.GTS, "VIP TTF-THE-H", "NL>DE")
    bookings = [Booking(de_nl, fee.GAS_YEAR, "2026/27", capacity=100000),
                Booking(de_nl, fee.QUARTER, "2026 Q4", capacity=50000, surcharge=10),
                Booking(nl_de, fee.MONTH, "2027-09", capacity=20000),
                Booking(de_nl, fee.GAS_YEAR, "2027/28", capacity=100000),
                Booking(nl_de, fee.DAY, "2027-10-05", capacity=30000),
                Booking(de_nl, fee.MONTH, "2025-12", capacity=10000)]
    results = [b.expected(table) for b in bookings]
    months = [(2026, 12), (2027, 10), (2027, 9), (2026, 1), (2029, 3)]
    batches = [{"rows": [b.row(catalog) for b in bookings],
                "names": {"in_gts_year": y, "in_gts_month": m},
                "read": ["out_gts_gas_year", "out_gts_rows", "out_gts_exposure", "out_total_row_EUR"]}
               for y, m in months]
    out = run_excel(workbook_path, batches, tmp_path)
    for got, as_of in zip(out, months):
        exposure = guarantee.gts_exposure(results, as_of)
        assert got["out_gts_gas_year"] == periods.gas_year_label(exposure.gas_year)
        assert got["out_gts_rows"] == exposure.rows
        assert round(got["out_gts_exposure"], 2) == exposure.exposure / 100
        totals = dict(zip(AMOUNT_COLUMNS, got["out_total_row_EUR"][0]))
        assert round(totals["Capacity fee"], 2) == sum(r.capacity_fee for r in results) / 100
        assert round(totals["Capacity fee guarantee"], 2) == exposure.exposure / 100
        assert round(totals["Total guarantee"], 2) == exposure.exposure / 100
    assert [g["out_gts_rows"] for g in out] == [3, 2, 3, 1, 0]

def test_totals_per_currency_and_in_eur(workbook_path, tmp_path):
    table, catalog = data()
    bookings = [b for b in all_bookings() if not isinstance(b.expected(table), fee.FeeError)
                and b.point.tso not in (points.GASCADE, points.GTS)][::5]
    results = [b.expected(table) for b in bookings]
    rates = {"HUF": Fraction("402.15"), "CZK": Fraction("24.36")}
    batch = {"rows": [b.row(catalog) for b in bookings],
             "names": {"in_rate_HUF": float(rates["HUF"]), "in_rate_CZK": float(rates["CZK"])},
             "read": ["out_total_row_EUR", "out_total_row_HUF", "out_total_row_CZK", "out_all_eur"]}
    out = run_excel(workbook_path, [batch], tmp_path)[0]
    fields = ["capacity_fee", "gfon_fee", "commodity_fee", "capacity_fee_guarantee", "gfon_fee_guarantee",
              "commodity_fee_guarantee", "vat", "total_guarantee"]
    sums = {c: [sum(getattr(r, f) or 0 for r in results if r.currency == c) for f in fields]
            for c in ("EUR", "HUF", "CZK")}
    assert {r.currency for r in results} == {"EUR", "HUF", "CZK"}
    for currency in sums:
        got = out[f"out_total_row_{currency}"][0]
        places = money.CURRENCY_DECIMALS[currency]
        assert [round(v, places) for v in got] == [round(v / 10 ** places, places) for v in sums[currency]]
    in_eur = [money.round_minor(sum((money.minor_to_major(sums[c][i], c) / rates.get(c, 1) for c in sums),
                                    Fraction(0)), "EUR") / 100 for i in range(len(fields))]
    assert [round(v, 2) for v in out["out_all_eur"][0]] == in_eur


# --- the snapshot button ------------------------------------------------------------------------

BUILT = Path(__file__).resolve().parents[1] / "excel" / "bank_guarantee_calculator.xlsm"
MACRO_SCRIPT = Path(__file__).with_name("guarantee_macro_check.ps1")


@pytest.mark.skipif(not BUILT.exists(), reason="the workbook has not been built")
def test_save_snapshot_makes_a_live_sheet_per_tso(tmp_path):
    _, catalog = data()
    eu = point(points.EUSTREAM, "Balassagyarmat", "HU>SK")
    fgsz = point(points.FGSZ, "Kiskundorozsma 2", "RS>HU") if any(
        p.name == "Kiskundorozsma 2" and p.flow == "RS>HU" for p in catalog.singles_of(points.FGSZ)) \
        else catalog.singles_of(points.FGSZ)[0]
    bookings = [
        Booking(eu, fee.GAS_YEAR, "2026/27", capacity=618000, stage=guarantee.BOOKED, ceghix=45.902),
        Booking(fgsz, fee.QUARTER, "2026 Q4", capacity=50000),
        Booking(eu, fee.QUARTER, "2027 Q2", capacity=1470145, stage=guarantee.BOOKED, ceghix=105.388, surcharge=1),
    ]
    cases, results = tmp_path / "cases.json", tmp_path / "results.json"
    cases.write_text(json.dumps({"workbook": str(BUILT), "rows": [b.row(catalog) for b in bookings], "runs": 2,
                                 "edit_capacity": 1000}), encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                    str(MACRO_SCRIPT), str(cases), str(results)], check=True, timeout=600, stdin=subprocess.DEVNULL)
    out = json.loads(results.read_text(encoding="utf-8"))
    stamp = date.today().isoformat()
    assert out["made"] == [f"Eustream {stamp}|FGSZ {stamp}", f"Eustream {stamp} (2)|FGSZ {stamp} (2)"]
    shown = [name for name in out["sheets"] if name not in ("Lists", "Points", "MonthPrices", "DayTariffs")]
    assert shown == ["Calculator", "How TSOs calculate", f"Eustream {stamp}", f"FGSZ {stamp}",
                     f"Eustream {stamp} (2)", f"FGSZ {stamp} (2)"]
    assert len(out["sheets"]) == len(shown) + 4  # the hidden data sheets are still there, untouched

    calculator, eustream, fgsz_sheet = out["before"]
    assert calculator["buttons"] == 2 and eustream["buttons"] == 0 and eustream["protected"]
    assert eustream["a1"] == "Eustream bookings" and eustream["a3"].startswith("Snapshot saved on ")
    assert [r[:12] for r in eustream["rows"]] == [calculator["rows"][0][:12], calculator["rows"][2][:12]]
    assert [r[12:] for r in eustream["rows"]] == [calculator["rows"][0][12:], calculator["rows"][2][12:]]
    assert [r[12:] for r in fgsz_sheet["rows"]] == [calculator["rows"][1][12:]]
    assert eustream["eur_total"] == pytest.approx(1359115.79 + 5523249.31)

    calc_after, snap_after = out["after"]
    assert calc_after["rows"] == calculator["rows"]  # the Calculator is untouched by an edit in the snapshot
    edited = dict(zip(RESULTS, snap_after["rows"][0][12:]))
    want = expected_row(Booking(eu, fee.GAS_YEAR, "2026/27", capacity=1000, stage=guarantee.BOOKED,
                                ceghix=45.902), data()[0])
    assert round(edited["Total guarantee"], 2) == want["Total guarantee"]
    assert snap_after["eur_total"] == pytest.approx(want["Total guarantee"] + 5523249.31)
