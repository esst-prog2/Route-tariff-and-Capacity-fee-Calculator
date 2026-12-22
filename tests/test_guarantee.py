"""Bank Guarantee Calculator rules (Eustream, Operational Order 7.6.2). Expected
figures are worked out by hand from the tariff cells."""

import warnings
from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest

from core import fee, guarantee, points, tariffs
from core.guarantee import AUCTION, BOOKED, CEGHIX_MESSAGE, calculate_guarantee
from core.points import BULGARTRANSGAZ, ENTRY, EUSTREAM, EXIT, FGSZ, GASCADE, GCA, GTS, NET4GAS, Point

from .helpers import make_row, make_table

EIC = "21Z000000000358C"
POINT = Point(EUSTREAM, "Test point", "SK>HU", EIC, EXIT)


def eus_row(valid_from, valid_to=None, prices=None):
    return make_row(eic=EIC, direction="Exit", valid_from=valid_from, valid_to=valid_to, operator=EUSTREAM,
                    currency="EUR", unit="kWh/h", prices=prices)


TABLE = make_table(eus_row("2025-10-01"))  # Year 1000, quarters 300, months 100, days 4 EUR per kWh/h


def guarantee_for(table, instrument, capacity, unit, stage, ceghix=None, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(table, POINT, instrument, start, end, capacity, unit, stage, ceghix)


# --- CEGHIX and the GfON rate ----------------------------------------------------------------

def test_gfon_rate_is_ceghix_plus_one_times_0_85_percent():
    assert guarantee.gfon_rate(Fraction(30)) == Fraction("0.2635")
    assert guarantee.gfon_rate(Fraction(40)) == Fraction("0.3485")
    assert guarantee.gfon_rate(Fraction("30.12")) == Fraction("0.264520")  # not rounded


@pytest.mark.parametrize("text", ["", None, "0", "-5", "abc"])
def test_ceghix_must_be_a_positive_number(text):
    assert guarantee.parse_ceghix(text) == fee.FeeError(CEGHIX_MESSAGE)
    result = guarantee_for(TABLE, fee.MONTH, "10", "kWh/h", BOOKED, text, year=2026, month=2)
    assert result == fee.FeeError(CEGHIX_MESSAGE)


def test_ceghix_accepts_a_decimal_comma():
    assert guarantee.parse_ceghix("30,5") == Fraction("30.5")


def test_auction_ignores_the_ceghix_box():
    result = guarantee_for(TABLE, fee.MONTH, "10", "kWh/h", AUCTION, "abc", year=2026, month=2)
    assert result.gfon_fee is None and result.gfon_fee_guarantee is None


def test_capacity_and_tariff_messages_come_from_tab_2():
    assert guarantee_for(TABLE, fee.MONTH, "0", "kWh/h", BOOKED, "30", year=2026, month=2) == \
        fee.FeeError(fee.CAPACITY_MESSAGE)
    missing = guarantee_for(TABLE, fee.MONTH, "10", "kWh/h", BOOKED, "30", year=2025, month=9)
    assert isinstance(missing, fee.NoTariffError)


# --- Eustream rule on hand-made rows ---------------------------------------------------------

def test_quarter_guarantees_two_of_three_months():
    # 10 kWh/h x 300 = 3,000.00, invoiced 1,000.00 a month. GfON at CEGHIX 99: 0.85 EUR/MWh;
    # 0.24 MWh a day x 92 days = 22.08 MWh -> 18.768; October and December, 62 days = 14.88 MWh -> 12.648.
    result = guarantee_for(TABLE, fee.QUARTER, "10", "kWh/h", BOOKED, "99", year=2026, quarter=4)
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (300000, 200000)
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (1877, 1265)
    assert result.total_guarantee == 201265


def test_gas_year_takes_the_two_dearest_months_across_a_tariff_change():
    # 10 kWh/h at Year 1200 until April 2026 = 1,000.00 a month, at 2400 from May = 2,000.00 a month.
    table = make_table(eus_row("2025-10-01", "2026-04-30", {"Year": 1200.0}), eus_row("2026-05-01", None, {"Year": 2400.0}))
    result = guarantee_for(table, fee.GAS_YEAR, "10", "kWh/h", AUCTION, gas_year=2025)
    assert [line.amount for line in result.fee.invoice] == [100000] * 7 + [200000] * 5
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (1700000, 400000)
    assert result.total_guarantee == 400000


def test_gas_year_gfon_uses_the_two_31_day_months():
    # 0.24 MWh a day: 365 days = 87.6 MWh -> 74.46; two 31-day months = 14.88 MWh -> 12.648.
    result = guarantee_for(TABLE, fee.GAS_YEAR, "10", "kWh/h", BOOKED, "99", gas_year=2025)
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (7446, 1265)


def test_month_in_kwh_d_guarantees_the_whole_fee():
    # 240 kWh/d = 10 kWh/h x 100 = 1,000.00; February 2026: 0.24 MWh x 28 = 6.72 MWh -> 5.712.
    result = guarantee_for(TABLE, fee.MONTH, "240", "kWh/d", BOOKED, "99", year=2026, month=2)
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (100000, 100000)
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (571, 571)
    assert result.total_guarantee == 100571


def test_day_at_auction_has_no_gfon():
    result = guarantee_for(TABLE, fee.DAY, "10", "kWh/h", AUCTION, day=date(2026, 2, 3))
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (4000, 4000)
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (None, None)
    assert result.total_guarantee == 4000


def test_gfon_rounds_half_up_to_cents():
    # 125 kWh/h on one day = 3 MWh x (CEGHIX 29 + 1) x 0.0085 = 0.765 -> 0.77 (half to even would give 0.76).
    result = guarantee_for(TABLE, fee.DAY, "125", "kWh/h", BOOKED, "29", day=date(2026, 2, 3))
    assert result.gfon_fee == 77


def test_every_tso_has_a_rule_and_a_note_and_only_eustream_is_staged():
    assert list(guarantee.GUARANTEE_RULES) == [EUSTREAM, GCA, FGSZ, NET4GAS, BULGARTRANSGAZ, GASCADE, GTS]
    assert list(guarantee.GUARANTEE_NOTES) == [EUSTREAM, GCA, FGSZ, NET4GAS, BULGARTRANSGAZ, GASCADE, GTS]
    assert guarantee.STAGED_TSOS == {EUSTREAM}


def test_eustream_still_needs_a_stage():
    start, end = fee.resolve_period(fee.MONTH, year=2026, month=2)
    with pytest.raises(ValueError):
        calculate_guarantee(TABLE, POINT, fee.MONTH, start, end, "10", "kWh/h", None)


# --- Gas Connect Austria rule on hand-made rows (GTC IV para. 15) -----------------------------

GCA_EIC = "21Z000000000003C"
GCA_POINT = Point(GCA, "Test point", "AT>HU", GCA_EIC, EXIT)


def gca_row(valid_from, valid_to=None, prices=None):
    return make_row(eic=GCA_EIC, direction="Exit", valid_from=valid_from, valid_to=valid_to, operator=GCA,
                    currency="EUR", unit="kWh/h", prices=prices)


GCA_TABLE = make_table(gca_row("2025-10-01"))  # Year 1000, quarters 300, months 100, days 4 EUR per kWh/h


def gca_for(table, instrument, capacity, unit, surcharge=None, stage=None, ceghix=None, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(table, GCA_POINT, instrument, start, end, capacity, unit, stage, ceghix, surcharge)


def test_gca_quarter_takes_the_first_two_months():
    # 10 kWh/h x 300 = 3,000.00, invoiced 1,000.00 a month; no GfON. Commodity at the exit rate 0.11963:
    # 0.24 MWh a day x 92 days = 22.08 MWh -> 2.64; October and November, 61 days = 14.64 MWh -> 1.75.
    result = gca_for(GCA_TABLE, fee.QUARTER, "10", "kWh/h", year=2026, quarter=4)
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (300000, 200000)
    assert (result.commodity_fee, result.commodity_fee_guarantee) == (264, 175)
    assert result.total_guarantee == 200175
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (None, None)


def test_gca_commodity_rate_by_date_and_direction():
    rate = guarantee.gca_commodity_rate
    assert rate(date(2025, 12, 31), EXIT) == 0  # no rate known before 2026
    assert (rate(date(2026, 1, 1), ENTRY), rate(date(2026, 12, 31), EXIT)) == (Fraction("0.03322"), Fraction("0.11963"))
    assert (rate(date(2027, 1, 1), ENTRY), rate(date(2030, 6, 1), EXIT)) == (Fraction("0.07914"), Fraction("0.2586"))


def test_gca_commodity_rounds_half_up_once():
    # 625 kWh/h x 24 / 1000 = 15 MWh a day; a February 2026 month = 420 MWh x 0.03322 = 13.9524 -> 13.95 at entry.
    entry = Point(GCA, "Test point", "HU>AT", GCA_EIC, ENTRY)
    table = make_table(make_row(eic=GCA_EIC, direction="Entry", operator=GCA, currency="EUR", unit="kWh/h"))
    start, end = fee.resolve_period(fee.MONTH, year=2026, month=2)
    result = calculate_guarantee(table, entry, fee.MONTH, start, end, "625", "kWh/h", None)
    assert (result.commodity_fee, result.commodity_fee_guarantee) == (1395, 1395)


def test_gca_gas_year_takes_the_first_three_months_not_the_dearest():
    # 10 kWh/h at Year 1200 in 2025 = 1,000.00 a month, at 2400 from 1 January 2026 = 2,000.00 a month.
    table = make_table(gca_row("2025-10-01", "2025-12-31", {"Year": 1200.0}), gca_row("2026-01-01", None, {"Year": 2400.0}))
    result = gca_for(table, fee.GAS_YEAR, "10", "kWh/h", gas_year=2025)
    assert [line.amount for line in result.fee.invoice] == [100000] * 3 + [200000] * 9
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (2100000, 300000)


def test_gca_month_in_kwh_d_guarantees_the_whole_fee():
    # 240 kWh/d x 28 days = 6.72 MWh x 0.11963 = 0.80 commodity.
    result = gca_for(GCA_TABLE, fee.MONTH, "240", "kWh/d", year=2026, month=2)
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (100000, 100000)
    assert (result.commodity_fee, result.commodity_fee_guarantee, result.total_guarantee) == (80, 80, 100080)


def test_gca_day_has_no_security_deposit():
    result = gca_for(GCA_TABLE, fee.DAY, "10", "kWh/h", day=date(2026, 2, 3))
    assert (result.capacity_fee, result.commodity_fee) == (4000, 3)  # 0.24 MWh x 0.11963 = 0.03
    assert (result.capacity_fee_guarantee, result.commodity_fee_guarantee, result.total_guarantee) == (None, None, None)
    assert guarantee.is_gca_day(GCA_POINT, fee.DAY) and not guarantee.is_gca_day(POINT, fee.DAY)
    assert not guarantee.is_gca_day(GCA_POINT, fee.MONTH)


def test_gca_ignores_the_stage_and_the_ceghix():
    result = gca_for(GCA_TABLE, fee.MONTH, "10", "kWh/h", stage=BOOKED, ceghix="abc", year=2026, month=2)
    assert (result.capacity_fee_guarantee, result.gfon_fee) == (100000, None)


def test_gca_surcharge_raises_the_first_months():
    # 3,000.00 + 15% = 3,450.00, invoiced 1,150.00 a month; the first two months 2,300.00.
    result = gca_for(GCA_TABLE, fee.QUARTER, "10", "kWh/h", "15", year=2026, quarter=4)
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (345000, 230000)
    assert gca_for(GCA_TABLE, fee.QUARTER, "10", "kWh/h", "-1", year=2026, quarter=4) == \
        fee.FeeError(guarantee.SURCHARGE_MESSAGE)


def test_gca_note_covers_the_rule():
    note = guarantee.GUARANTEE_NOTES[GCA]
    for text in ("first two months", "first three months", "EUR 100,000", "5 working days after", "German one is binding",
                 "commodity charge", "0.03322", "0.11963", "0.07914", "0.2586", "before 1 January 2026"):
        assert text in note


# --- the spec's worked figures on the real tariff file ----------------------------------------

@pytest.fixture(scope="module")
def real():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        table = tariffs.load_tariffs(tariffs.DEFAULT_PATH).table
    catalog = points.build_catalog(table)
    point = next(p for p in catalog.singles_of(EUSTREAM) if p.name == "Balassagyarmat" and p.flow == "SK>HU")
    return table, point


def real_guarantee(real, instrument, capacity, unit, stage, ceghix=None, **selection):
    table, point = real
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(table, point, instrument, start, end, capacity, unit, stage, ceghix)


def test_balassagyarmat_quarter_booked_and_at_auction(real):
    booked = real_guarantee(real, fee.QUARTER, "100000", "kWh/h", BOOKED, "30", year=2026, quarter=4)
    assert (booked.capacity_fee, booked.capacity_fee_guarantee) == (36134400, 24089600)
    assert (booked.gfon_fee, booked.gfon_fee_guarantee) == (5818080, 3920880)
    assert booked.total_guarantee == 28010480
    auction = real_guarantee(real, fee.QUARTER, "100000", "kWh/h", AUCTION, year=2026, quarter=4)
    assert auction.total_guarantee == 24089600


def test_balassagyarmat_gas_year_across_the_may_2026_tariff(real):
    result = real_guarantee(real, fee.GAS_YEAR, "10000", "kWh/h", BOOKED, "40", gas_year=2025)
    assert [line.amount for line in result.fee.invoice] == [730000] * 7 + [803000] * 5
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (9125000, 1606000)
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (3052860, 518568)
    assert result.total_guarantee == 2124568


def test_balassagyarmat_month_in_kwh_d_and_day_at_auction(real):
    month = real_guarantee(real, fee.MONTH, "2400000", "kWh/d", BOOKED, "30", year=2027, month=1)
    assert (month.capacity_fee, month.capacity_fee_guarantee) == (12045600, 12045600)
    assert (month.gfon_fee, month.gfon_fee_guarantee) == (1960440, 1960440)
    assert month.total_guarantee == 14006040
    day = real_guarantee(real, fee.DAY, "100000", "kWh/h", AUCTION, day=date(2026, 12, 5))
    assert (day.capacity_fee, day.capacity_fee_guarantee, day.total_guarantee) == (789600, 789600, 789600)
    assert month.total_guarantee + day.total_guarantee + 28010480 == 42806120  # the spec's list total


def test_mosonmagyarovar_gca_figures_of_the_spec(real):
    table, _ = real
    point = next(p for p in points.build_catalog(table).singles_of(GCA) if p.name == "Mosonmagyaróvár" and p.flow == "AT>HU")

    def gca(instrument, capacity, unit, surcharge=None, **selection):
        start, end = fee.resolve_period(instrument, **selection)
        return calculate_guarantee(table, point, instrument, start, end, capacity, unit, None, None, surcharge)

    def amounts(r):
        return r.capacity_fee, r.capacity_fee_guarantee, r.commodity_fee, r.commodity_fee_guarantee, r.total_guarantee

    quarter = gca(fee.QUARTER, "120000", "kWh/h", year=2026, quarter=4)
    assert [line.amount for line in quarter.fee.invoice] == [5003200] * 3
    assert amounts(quarter) == (15009600, 10006400, 3169716, 2101660, 12108060)
    year = gca(fee.GAS_YEAR, "120000", "kWh/h", gas_year=2025)
    assert [line.amount for line in year.fee.invoice] == [2140000] * 3 + [3970000] * 9
    assert amounts(year) == (42150000, 6420000, 9405789, 0, 6420000)  # no commodity rate in 2025
    year = gca(fee.GAS_YEAR, "120000", "kWh/h", gas_year=2026)
    assert amounts(year)[1:] == (11910000, 23501883, 3169716, 15079716)
    month = gca(fee.MONTH, "2880000", "kWh/d", year=2027, month=1)
    assert amounts(month) == (6267600, 6267600, 2308781, 2308781, 8576381)
    december = gca(fee.MONTH, "150000", "kWh/h", year=2026, month=12)  # the user's example
    assert (december.commodity_fee, december.commodity_fee_guarantee) == (1335071, 1335071)
    day = gca(fee.DAY, "120000", "kWh/h", day=date(2026, 12, 5))
    assert amounts(day) == (261600, None, 34453, None, None)
    surcharged = gca(fee.QUARTER, "120000", "kWh/h", "10", year=2026, quarter=4)
    assert [line.amount for line in surcharged.fee.invoice] == [5503520] * 3
    assert amounts(surcharged) == (16510560, 11007040, 3169716, 2101660, 13108700)
    day_surcharged = gca(fee.DAY, "120000", "kWh/h", "2,5", day=date(2026, 12, 5))
    assert amounts(day_surcharged) == (268140, None, 34453, None, None)

    entry = next(p for p in points.build_catalog(table).singles_of(GCA) if p.name == "VIP Oberkappel" and p.flow == "DE>AT")
    start, end = fee.resolve_period(fee.QUARTER, year=2027, quarter=1)
    oberkappel = calculate_guarantee(table, entry, fee.QUARTER, start, end, "120000", "kWh/h", None)
    assert (oberkappel.commodity_fee, oberkappel.commodity_fee_guarantee) == (2051309, 1344747)


# --- FGSZ rule on hand-made rows (GTC 4.d 7.5) -------------------------------------------------

FGSZ_EIC = "21Z000000000236Q"
FGSZ_EXIT = Point(FGSZ, "Test point", "HU>RO", FGSZ_EIC, EXIT)
FGSZ_ENTRY = Point(FGSZ, "Test point", "RO>HU", FGSZ_EIC, ENTRY)
FGSZ_TABLE = make_table(  # Year 1000, quarters 300, months 100, days 4 HUF per kWh/h, both directions
    make_row(eic=FGSZ_EIC, direction="Exit", operator=FGSZ, valid_to=None),
    make_row(eic=FGSZ_EIC, direction="Entry", operator=FGSZ, valid_to=None),
)


def fgsz_for(point, instrument, capacity, unit="kWh/h", surcharge=None, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(FGSZ_TABLE, point, instrument, start, end, capacity, unit, None, None, surcharge)


def fgsz_amounts(r):
    return r.capacity_fee, r.commodity_fee, r.capacity_fee_guarantee, r.commodity_fee_guarantee, r.vat, r.total_guarantee


def test_fgsz_quarter_at_an_exit_point():
    # K = 10 kWh/h x 300 = 3,000 HUF -> 1/3 = 1,000. F = 0.24 MWh x 92 days = 22.08 MWh x 29.22 = 645.1776 -> 645;
    # 2/3 x 645.1776 x 0.8005 = 344.31 -> 344. VAT 27% of 1,344 = 362.88 -> 363. Total 1,707.
    result = fgsz_for(FGSZ_EXIT, fee.QUARTER, "10", year=2026, quarter=4)
    assert result.currency == "HUF"
    assert fgsz_amounts(result) == (3000, 645, 1000, 344, 363, 1707)
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (None, None)


def test_fgsz_gas_year_takes_exact_twelfths():
    # K = 10,000 -> 1/12 = 833.33 -> 833. F = 87.6 MWh x 29.22 = 2,559.672; 2/12 x F x 0.8005 = 341.50 -> 342.
    # VAT 27% of 1,175 = 317.25 -> 317. Total 1,492.
    result = fgsz_for(FGSZ_EXIT, fee.GAS_YEAR, "10", gas_year=2026)
    assert fgsz_amounts(result) == (10000, 2560, 833, 342, 317, 1492)


def test_fgsz_month_and_day_take_the_whole_fee():
    # Month: 240 kWh/d = 10 kWh/h x 100 = 1,000; F = 0.24 x 28 = 6.72 MWh x 29.22 = 196.36; x 0.8005 = 157.18 -> 157.
    month = fgsz_for(FGSZ_EXIT, fee.MONTH, "240", "kWh/d", year=2027, month=2)
    assert fgsz_amounts(month) == (1000, 196, 1000, 157, 312, 1469)
    # Day: 10 kWh/h x 4 = 40; F = 0.24 x 29.22 = 7.01; x 0.8005 = 5.61 -> 6; VAT 27% of 46 = 12.42 -> 12.
    day = fgsz_for(FGSZ_EXIT, fee.DAY, "10", day=date(2026, 12, 5))
    assert fgsz_amounts(day) == (40, 7, 40, 6, 12, 58)


def test_fgsz_entry_point_has_no_volume_fee():
    result = fgsz_for(FGSZ_ENTRY, fee.QUARTER, "10", year=2026, quarter=4)
    assert fgsz_amounts(result) == (3000, 0, 1000, 0, 270, 1270)


def test_fgsz_surcharge_raises_the_capacity_part_not_the_volume_fee():
    # 3,000 + 10% = 3,300 -> 1/3 = 1,100; the volume part stays 344; VAT 27% of 1,444 = 389.88 -> 390.
    result = fgsz_for(FGSZ_EXIT, fee.QUARTER, "10", surcharge="10", year=2026, quarter=4)
    assert fgsz_amounts(result) == (3300, 645, 1100, 344, 390, 1834)


def test_fgsz_rounds_each_part_half_away_from_zero():
    # 3 kWh/h quarter: K = 900 -> 300; F = 6.624 MWh x 29.22 = 193.553; 2/3 x F x 0.8005 = 103.29 -> 103;
    # VAT 27% of 403 = 108.81 -> 109. A day at 25 kWh/h: K = 100; F = 0.6 MWh x 29.22 = 17.532 -> 18;
    # x 0.8005 = 14.03 -> 14; VAT 27% of 114 = 30.78 -> 31; total 145.
    assert fgsz_amounts(fgsz_for(FGSZ_EXIT, fee.QUARTER, "3", year=2026, quarter=4)) == (900, 194, 300, 103, 109, 512)
    assert fgsz_amounts(fgsz_for(FGSZ_EXIT, fee.DAY, "25", day=date(2026, 12, 5))) == (100, 18, 100, 14, 31, 145)


def test_fgsz_note_covers_the_rule():
    note = guarantee.GUARANTEE_NOTES[FGSZ]
    for text in ("1/12", "1/3", "29.22 HUF/MWh", "80.05%", "27%", "HUF 10,000,000", "HUF 35,000,000",
                 "60 days after the service period", "0.0833", "5/12", "BB", "7.3"):
        assert text in note


def test_fgsz_figures_of_the_spec(real):
    table, _ = real
    catalog = points.build_catalog(table)

    def fgsz(name, flow, instrument, capacity, unit="kWh/h", surcharge=None, **selection):
        point = next(p for p in catalog.singles_of(FGSZ) if p.name == name and p.flow == flow)
        start, end = fee.resolve_period(instrument, **selection)
        return fgsz_amounts(calculate_guarantee(table, point, instrument, start, end, capacity, unit, None, None,
                                                surcharge))

    assert len(catalog.singles_of(FGSZ)) == 14
    assert fgsz("Csanádpalota", "HU>RO", fee.QUARTER, "100000", year=2026, quarter=4) == \
        (43362631, 6451776, 14454210, 3443098, 4832273, 22729581)
    assert fgsz("Csanádpalota", "HU>RO", fee.GAS_YEAR, "100000", gas_year=2026) == \
        (132648000, 25596720, 11054000, 3415029, 3906638, 18375667)
    assert fgsz("Csanádpalota", "HU>RO", fee.GAS_YEAR, "100000", gas_year=2025) == \
        (132727000, 25596720, 11060583, 3415029, 3908415, 18384027)
    assert fgsz("Csanádpalota", "HU>RO", fee.MONTH, "2400000", "kWh/d", year=2027, month=1) == \
        (19074782, 2173968, 19074782, 1740261, 5620062, 26435105)
    assert fgsz("Csanádpalota", "HU>RO", fee.DAY, "100000", day=date(2026, 12, 5)) == \
        (1047919, 70128, 1047919, 56137, 298095, 1402151)
    assert fgsz("Mosonmagyaróvár", "AT>HU", fee.QUARTER, "100000", year=2026, quarter=4) == \
        (37562771, 0, 12520924, 0, 3380649, 15901573)
    assert fgsz("Csanádpalota", "HU>RO", fee.QUARTER, "100000", surcharge="10", year=2026, quarter=4) == \
        (47698894, 6451776, 15899631, 3443098, 5222537, 24565266)


# --- NET4GAS rule (Network Code Annex 1, 9.i: one monthly payment) -----------------------------

N4G_EIC = "21Z000000000061Z"
N4G_EXIT = Point(NET4GAS, "Test point", "CZ>SK", N4G_EIC, EXIT)
N4G_TABLE = make_table(  # 2026: Year 1200, quarters 300, months 100, days 4 CZK per kWh/h; 2027: Year 2400
    make_row(eic=N4G_EIC, direction="Exit", operator=NET4GAS, currency="CZK", unit="kWh/h",
             valid_from="2026-01-01", valid_to="2026-12-31", prices={"Year": 1200}),
    make_row(eic=N4G_EIC, direction="Exit", operator=NET4GAS, currency="CZK", unit="kWh/h",
             valid_from="2027-01-01", valid_to="2027-12-31", prices={"Year": 2400}),
)


def net4gas_for(instrument, capacity, unit="kWh/h", surcharge=None, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(N4G_TABLE, N4G_EXIT, instrument, start, end, capacity, unit, None, None, surcharge,
                               "100", "25")


def net4gas_amounts(r):
    return (r.capacity_fee, r.gfon_fee, r.commodity_fee, r.capacity_fee_guarantee, r.gfon_fee_guarantee,
            r.commodity_fee_guarantee, r.vat, r.total_guarantee)


def test_net4gas_gas_year_takes_its_most_expensive_month():
    # 10 kWh/h at an exit point: Oct-Dec 2026 at 1,200 / 12 x 10 = 1,000 each, Jan-Sep 2027 at 2,400 / 12 x 10 = 2,000 each.
    result = net4gas_for(fee.GAS_YEAR, "10", gas_year=2026)
    assert result.currency == "CZK"
    # Variable part: 87.6 MWh x 100 EUR/MWh x 0.0009 x 25 CZK/EUR = 197.10 CZK, shown but not secured.
    assert net4gas_amounts(result) == (2100000, None, 19710, 200000, None, None, None, 200000)


def test_net4gas_quarter_month_and_day():
    assert net4gas_for(fee.QUARTER, "10", year=2026, quarter=4).capacity_fee_guarantee == 100000  # one third
    month = net4gas_for(fee.MONTH, "240", "kWh/d", year=2026, month=11)  # 10 kWh/h x 100 = the whole fee
    assert (month.capacity_fee, month.total_guarantee) == (100000, 100000)
    day = net4gas_for(fee.DAY, "10", day=date(2026, 12, 5))
    assert (day.capacity_fee, day.total_guarantee) == (4000, 4000)


def test_net4gas_surcharge_raises_the_guarantee():
    result = net4gas_for(fee.QUARTER, "10", surcharge="10", year=2026, quarter=4)
    assert (result.capacity_fee, result.total_guarantee) == (330000, 110000)


N4G_ENTRY = Point(NET4GAS, "Test point", "SK>CZ", N4G_EIC, ENTRY)
N4G_TABLE_BOTH = make_table(  # 2026, both directions: months 100 CZK per kWh/h
    make_row(eic=N4G_EIC, direction="Exit", operator=NET4GAS, currency="CZK", unit="kWh/h",
             valid_from="2026-01-01", valid_to="2026-12-31"),
    make_row(eic=N4G_EIC, direction="Entry", operator=NET4GAS, currency="CZK", unit="kWh/h",
             valid_from="2026-01-01", valid_to="2026-12-31"),
)


def net4gas_variable(point, ote, czk_rate, capacity="10", surcharge=None):
    start, end = fee.resolve_period(fee.MONTH, year=2026, month=11)
    return calculate_guarantee(N4G_TABLE_BOTH, point, fee.MONTH, start, end, capacity, "kWh/h", None, None, surcharge,
                               ote, czk_rate)


def test_net4gas_variable_part_at_an_exit_point_is_shown_but_not_secured():
    # 10 kWh/h in November: 0.24 MWh/d x 30 = 7.2 MWh x 100 EUR/MWh x 0.0009 x 25 CZK/EUR = 16.20 CZK.
    result = net4gas_variable(N4G_EXIT, "100", "25")
    assert (result.commodity_fee, result.commodity_fee_guarantee) == (1620, None)
    assert (result.capacity_fee_guarantee, result.total_guarantee) == (100000, 100000)


def test_net4gas_variable_part_ignores_the_surcharge_and_accepts_decimal_commas():
    # 7.2 MWh x 107.7 x 0.0009 x 24.36 = 17.0008 -> 17.00 CZK. ("107,705" would be read as 107,705, as everywhere.)
    result = net4gas_variable(N4G_EXIT, "107,7", "24,36", surcharge="10")
    assert (result.capacity_fee, result.commodity_fee) == (110000, 1700)


@pytest.mark.parametrize("ote, rate, message", [
    ("", "25", guarantee.OTE_MESSAGE), ("0", "25", guarantee.OTE_MESSAGE), ("abc", "25", guarantee.OTE_MESSAGE),
    ("100", "", guarantee.CZK_RATE_MESSAGE), ("100", "-1", guarantee.CZK_RATE_MESSAGE),
])
def test_net4gas_exit_needs_the_ote_index_and_rate(ote, rate, message):
    assert net4gas_variable(N4G_EXIT, ote, rate) == fee.FeeError(message)
    assert message in ("The OTE index must be a positive number.", "The CZK per EUR rate must be a positive number.")


def test_net4gas_entry_has_no_variable_part_and_needs_no_inputs():
    result = net4gas_variable(N4G_ENTRY, None, None)
    assert (result.commodity_fee, result.commodity_fee_guarantee, result.total_guarantee) == (0, None, 100000)
    assert not guarantee.asks_variable_inputs(N4G_ENTRY) and guarantee.asks_variable_inputs(N4G_EXIT)


def test_net4gas_note_covers_the_rule():
    note = guarantee.GUARANTEE_NOTES[NET4GAS]
    for text in ("7 December 2017", "Credit Limit", "monthly payment", "most expensive month", "Daily auction risk",
                 "Balancing-transmission risk", "21%", "reverse-charged", "20%, 10% or 5% of equity",
                 "2 calendar months before the first gas day", "90 calendar days", "BBB-",
                 "OTE index (EUR/MWh) × 0.0009 × CZK per EUR", "not included in the credit exposure"):
        assert text in note


def test_net4gas_figures_of_the_spec(real):
    table, _ = real
    catalog = points.build_catalog(table)

    def n4g(flow, instrument, capacity, unit="kWh/h", surcharge=None, **selection):
        return n4g_result(flow, instrument, capacity, unit, surcharge, **selection)[:4]

    def n4g_result(flow, instrument, capacity, unit="kWh/h", surcharge=None, ote="107.705", rate="24.36",
                   **selection):
        point = next(p for p in catalog.singles_of(NET4GAS) if p.name == "Lanžhot" and p.flow == flow)
        start, end = fee.resolve_period(instrument, **selection)
        r = calculate_guarantee(table, point, instrument, start, end, capacity, unit, None, None, surcharge, ote,
                                rate)
        return r.currency, r.capacity_fee, r.capacity_fee_guarantee, r.total_guarantee, r.commodity_fee

    # NET4GAS's calculator: Lanzhot exit, BTS Year, 480 MWh/d -> variable part 413,704.04 CZK (175,200 MWh).
    assert n4g_result("CZ>SK", fee.GAS_YEAR, "480000", "kWh/d", gas_year=2026)[4] == 41370404
    assert n4g_result("CZ>SK", fee.QUARTER, "100000", year=2026, quarter=4)[4] == 52138043
    assert n4g_result("SK>CZ", fee.QUARTER, "100000", ote=None, rate=None, year=2026, quarter=4)[4] == 0

    assert len(catalog.singles_of(NET4GAS)) == 6
    assert n4g("CZ>SK", fee.QUARTER, "100000", year=2026, quarter=4) == ("CZK", 239553600, 79851200, 79851200)
    assert n4g("CZ>SK", fee.GAS_YEAR, "100000", gas_year=2026) == ("CZK", 900000000, 76000000, 76000000)
    assert n4g("CZ>SK", fee.GAS_YEAR, "100000", gas_year=2025) == ("CZK", 1038000000, 130000000, 130000000)
    assert n4g("CZ>SK", fee.MONTH, "2400000", "kWh/d", year=2027, month=1) == ("CZK", 96820800, 96820800, 96820800)
    assert n4g("CZ>SK", fee.DAY, "100000", day=date(2026, 12, 5)) == ("CZK", 3549600, 3549600, 3549600)
    assert n4g("SK>CZ", fee.QUARTER, "100000", year=2026, quarter=4) == ("CZK", 114648000, 38216000, 38216000)
    assert n4g("CZ>SK", fee.QUARTER, "100000", surcharge="10", year=2026, quarter=4) == \
        ("CZK", 263508960, 87836320, 87836320)


# --- Bulgartransgaz rule (GTC 8.10-8.11: a share of the product's value, plus 20% VAT) -------------

BTG_EIC = "21Z000000000020C"
BTG_EXIT = Point(BULGARTRANSGAZ, "Test point", "BG>GR", BTG_EIC, EXIT)
BTG_TABLE = make_table(  # Year 1000, quarters 300, months 100, days 4 EUR per kWh/d (Bulgartransgaz's unit)
    make_row(eic=BTG_EIC, direction="Exit", operator=BULGARTRANSGAZ, currency="EUR", unit="kWh/d", valid_to=None),
)


def btg_for(instrument, capacity="10", surcharge=None, bundled=False, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(BTG_TABLE, BTG_EXIT, instrument, start, end, capacity, "kWh/d", None, None, surcharge,
                               bundled=bundled)


def btg_amounts(r):
    return (r.capacity_fee, r.gfon_fee, r.commodity_fee, r.capacity_fee_guarantee, r.gfon_fee_guarantee,
            r.commodity_fee_guarantee, r.vat, r.total_guarantee)


@pytest.mark.parametrize("instrument, selection, amounts", [
    # 10 kWh/d: a gas year 10,000 EUR -> 6% = 600 + 20% VAT 120; a quarter 3,000 -> 25% = 750 + 150;
    # a month 1,000 -> 70% = 700 + 140; a day 40 -> 100% = 40 + 8.
    (fee.GAS_YEAR, dict(gas_year=2026), (1000000, 60000, 12000, 72000)),
    (fee.QUARTER, dict(year=2026, quarter=4), (300000, 75000, 15000, 90000)),
    (fee.MONTH, dict(year=2026, month=11), (100000, 70000, 14000, 84000)),
    (fee.DAY, dict(day=date(2026, 12, 5)), (4000, 4000, 800, 4800)),
])
def test_bulgartransgaz_reserves_its_share_plus_vat(instrument, selection, amounts):
    result = btg_for(instrument, **selection)
    assert result.currency == "EUR"
    fee_, reserved, vat, total = amounts
    assert btg_amounts(result) == (fee_, None, None, reserved, None, None, vat, total)


def test_bulgartransgaz_counts_the_full_premium_or_half_of_it_when_bundled():
    # A quarter at +10%: 3,300 -> 25% = 825 + 165 VAT. Bundled: 3,000 + 5% = 3,150 -> 787.50 + 157.50;
    # the capacity fee shown still has the full premium.
    assert btg_amounts(btg_for(fee.QUARTER, surcharge="10", year=2026, quarter=4)) == \
        (330000, None, None, 82500, None, None, 16500, 99000)
    assert btg_amounts(btg_for(fee.QUARTER, surcharge="10", bundled=True, year=2026, quarter=4)) == \
        (330000, None, None, 78750, None, None, 15750, 94500)
    assert btg_for(fee.QUARTER, bundled=True, year=2026, quarter=4) == btg_for(fee.QUARTER, year=2026, quarter=4)


def test_bulgartransgaz_rounds_the_reserve_and_the_vat_half_up_to_cents():
    # 3 kWh/d, a month in November 2026: 300 EUR -> 70% = 210.00. A day at 0.125 kWh/d: 0.50 EUR -> 0.50, VAT 0.10.
    # A quarter at 1 kWh/d, +0.01%: 300.03 -> 25% = 75.0075 -> 75.01; VAT 15.002 -> 15.00.
    assert btg_amounts(btg_for(fee.MONTH, "3", year=2026, month=11))[3:] == (21000, None, None, 4200, 25200)
    assert btg_for(fee.DAY, "0.125", day=date(2026, 12, 5)).total_guarantee == 60
    quarter = btg_for(fee.QUARTER, "1", surcharge="0.01", year=2026, quarter=4)
    assert (quarter.capacity_fee_guarantee, quarter.vat, quarter.total_guarantee) == (7501, 1500, 9001)


def test_bundled_is_ignored_for_other_tsos():
    start, end = fee.resolve_period(fee.QUARTER, year=2026, quarter=4)
    plain = calculate_guarantee(TABLE, POINT, fee.QUARTER, start, end, "10", "kWh/h", AUCTION, None, "10")
    bundled = calculate_guarantee(TABLE, POINT, fee.QUARTER, start, end, "10", "kWh/h", AUCTION, None, "10",
                                  bundled=True)
    assert plain == bundled
    assert guarantee.asks_bundled(BTG_EXIT) and not guarantee.asks_bundled(POINT)


def test_bulgartransgaz_note_covers_the_rule():
    note = guarantee.GUARANTEE_NOTES[BULGARTRANSGAZ]
    for text in ("15 September 2026", "6%", "25%", "70%", "100%", "including VAT", "half of the auction premium",
                 "20%", "EUR 2,500", "auction date", "5 working days", "45 days", "12 months", "rated at least **B**"):
        assert text in note


def test_bulgartransgaz_figures_of_the_spec(real):
    table, _ = real
    catalog = points.build_catalog(table)

    def btg(flow, instrument, capacity, unit="kWh/h", surcharge=None, bundled=False, **selection):
        point = next(p for p in catalog.singles_of(BULGARTRANSGAZ) if p.name == "Kulata/Sidirokastron"
                     and p.flow == flow)
        start, end = fee.resolve_period(instrument, **selection)
        r = calculate_guarantee(table, point, instrument, start, end, capacity, unit, None, None, surcharge,
                                bundled=bundled)
        return r.currency, r.capacity_fee, r.capacity_fee_guarantee, r.vat, r.total_guarantee

    assert len(catalog.singles_of(BULGARTRANSGAZ)) == 13
    assert btg("BG>GR", fee.QUARTER, "100000", year=2026, quarter=4) == ("EUR", 18425976, 4606494, 921299, 5527793)
    assert btg("BG>GR", fee.GAS_YEAR, "100000", gas_year=2026) == ("EUR", 49763832, 2985830, 597166, 3582996)
    assert btg("BG>GR", fee.MONTH, "2400000", "kWh/d", year=2027, month=1) == \
        ("EUR", 8520648, 5964454, 1192891, 7157345)
    assert btg("BG>GR", fee.DAY, "100000", day=date(2026, 12, 5)) == ("EUR", 343584, 343584, 68717, 412301)
    assert btg("GR>BG", fee.QUARTER, "100000", year=2026, quarter=4) == ("EUR", 10919664, 2729916, 545983, 3275899)
    assert btg("BG>GR", fee.QUARTER, "100000", surcharge="10", year=2026, quarter=4) == \
        ("EUR", 20268574, 5067143, 1013429, 6080572)
    assert btg("BG>GR", fee.QUARTER, "100000", surcharge="10", bundled=True, year=2026, quarter=4) == \
        ("EUR", 20268574, 4836819, 967364, 5804183)


# --- GASCADE rule (GTC 36.6, per booking: the higher of 2 x the average month and the first two months) -----

GSC_EIC = "21Z0000000004863"
GSC_EXIT = Point(GASCADE, "Test point", "DE>CZ", GSC_EIC, EXIT)
GSC_TABLE = make_table(  # Year 1000, quarters 300, months 100, days 4 EUR per kWh/h
    make_row(eic=GSC_EIC, direction="Exit", operator=GASCADE, currency="EUR", unit="kWh/h", valid_to=None),
)


def gascade_for(instrument, capacity="10", surcharge=None, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(GSC_TABLE, GSC_EXIT, instrument, start, end, capacity, "kWh/h", None, None, surcharge)


def gascade_fee(instrument, capacity="10", surcharge=None, **selection):
    return gascade_for(instrument, capacity, surcharge, **selection).fee


@pytest.mark.parametrize("instrument, selection, fee_", [
    (fee.GAS_YEAR, dict(gas_year=2026), 1000000),
    (fee.QUARTER, dict(year=2026, quarter=4), 300000),
    (fee.MONTH, dict(year=2026, month=11), 100000),
    (fee.DAY, dict(day=date(2026, 12, 5)), 4000),
])
def test_a_gascade_row_has_its_fee_but_no_guarantee_of_its_own(instrument, selection, fee_):
    result = gascade_for(instrument, **selection)
    assert result.currency == "EUR"
    assert btg_amounts(result) == (fee_, None, None, None, None, None, None, None)


def months(*pairs, capacity="10", surcharge=None):
    """GASCADE month products of `capacity` kWh/h (1,000 EUR at 10 kWh/h) for the (year, month) `pairs`."""
    return [gascade_fee(fee.MONTH, capacity, surcharge, year=y, month=m) for y, m in pairs]


def test_gascade_deposit_takes_the_next_two_months_for_a_new_shipper():
    # October and November 2026, 1,000 each. As of September 2026: no month before, so (a) is 0; (b) 2,000.
    deposit = guarantee.gascade_deposit(months((2026, 10), (2026, 11)), (2026, 9))
    assert (deposit.past_months, deposit.past_charges, deposit.twice_average, deposit.next_two_months,
            deposit.deposit) == (0, 0, 0, 200000, 200000)


def test_gascade_deposit_averages_over_the_months_of_use_and_adds_up_the_bookings():
    # October to December 2026 at 1,000 and January 2027 at 2,000 (20 kWh/h). As of December 2026:
    # (a) October + November = 2,000 over 2 months -> 2 x 1,000 = 2,000; (b) January 2,000 + February 0.
    fees = months((2026, 10), (2026, 11), (2026, 12)) + months((2027, 1), capacity="20")
    deposit = guarantee.gascade_deposit(fees, (2026, 12))
    assert (deposit.past_months, deposit.twice_average, deposit.next_two_months, deposit.deposit) == \
        (2, 200000, 200000, 200000)
    # As of February 2027: (a) October to January = 5,000 over 4 months -> 2,500; (b) March and April: 0.
    deposit = guarantee.gascade_deposit(fees, (2027, 2))
    assert (deposit.past_months, deposit.past_charges, deposit.twice_average, deposit.next_two_months) == \
        (4, 500000, 250000, 0)
    assert deposit.deposit == 250000
    # A month with no booking between two used months still counts: October and December only, as of January
    # 2027: 2,000 over 3 months -> 1,333.33.
    deposit = guarantee.gascade_deposit(months((2026, 10), (2026, 12)), (2027, 1))
    assert (deposit.past_months, deposit.twice_average) == (3, 133333)


def test_gascade_deposit_looks_back_twelve_months_at_most():
    # Every month from January 2026 to March 2028 at 1,000. As of December 2027 the past is December 2026 to
    # November 2027: 12 months, 12,000 -> 2,000; (b) January + February 2028 = 2,000.
    pairs = [(y, m) for y in (2026, 2027, 2028) for m in range(1, 13)][:27]
    deposit = guarantee.gascade_deposit(months(*pairs), (2027, 12))
    assert (deposit.past_months, deposit.past_charges, deposit.twice_average, deposit.next_two_months) == \
        (12, 1200000, 200000, 200000)


def test_gascade_deposit_rounds_twice_the_average_half_up_once():
    # Hand-made invoices: 0.01 EUR in January 2026, as of April -> 2 x 0.01 / 3 = 0.00667 -> 0.01;
    # 0.03 EUR over 12 months -> 0.005 -> 0.01 (half to even would give 0.00).
    day = gascade_fee(fee.DAY, day=date(2026, 1, 5))
    one_cent = replace(day, invoice=(replace(day.invoice[0], amount=1),), total=1)
    assert guarantee.gascade_deposit([one_cent], (2026, 4)).twice_average == 1
    three = replace(day, invoice=(replace(day.invoice[0], amount=3),), total=3)
    assert guarantee.gascade_deposit([three], (2027, 1)).twice_average == 1  # Jan 2026 to Dec 2026: 12 months


def test_gascade_deposit_counts_the_auction_surcharge():
    # October and November 2026 at +10%: 1,100 each; as of September 2026 (b) = 2,200.
    deposit = guarantee.gascade_deposit(months((2026, 10), (2026, 11), surcharge="10"), (2026, 9))
    assert deposit.deposit == 220000


def test_gascade_note_covers_the_rule():
    note = guarantee.GUARANTEE_NOTES[GASCADE]
    for text in ("31 July 2024", "Section 36", "higher", "past 12 months", "two following months",
                 "one deposit for all GASCADE rows", "Deposit as of", "6 months after admission", "7 business days",
                 "12 calendar months", "two months after the end of the contract", "**A-**", "BBB-",
                 "10% of its liable equity", "36a", "German version prevails"):
        assert text in note


def test_gascade_figures_of_the_spec(real):
    table, _ = real
    catalog = points.build_catalog(table)

    def gsc(flow, instrument, capacity="100000", surcharge=None, **selection):
        point = next(p for p in catalog.singles_of(GASCADE) if p.flow == flow)
        start, end = fee.resolve_period(instrument, **selection)
        return calculate_guarantee(table, point, instrument, start, end, capacity, "kWh/h", None, None, surcharge)

    assert [p.flow for p in catalog.singles_of(GASCADE)] == ["CZ>DE", "DE>CZ"]
    year = gsc("DE>CZ", fee.GAS_YEAR, "200000", gas_year=2026)
    month = gsc("DE>CZ", fee.MONTH, "450000", year=2027, month=1)
    assert (year.capacity_fee, year.total_guarantee) == (144939726, None)
    assert month.capacity_fee == 34922774

    def deposit(as_of, *results):
        d = guarantee.gascade_deposit([r.fee for r in results], as_of)
        return d.past_months, d.past_charges, d.twice_average, d.next_two_months, d.deposit

    assert deposit((2026, 12), year, month) == (2, 23597809, 23597809, 58555103, 58555103)
    assert deposit((2026, 9), year, month) == (0, 0, 0, 23597809, 23597809)
    assert deposit((2027, 6), year, month) == (8, 130995652, 32748913, 24833972, 32748913)
    assert deposit((2026, 12), year) == (2, 23597809, 23597809, 23632329, 23632329)
    entry = gsc("CZ>DE", fee.QUARTER, year=2026, quarter=4)
    assert deposit((2026, 9), entry) == (0, 0, 0, 12978794, 12978794)


# --- Auction surcharge -----------------------------------------------------------------------

def guarantee_with_surcharge(table, instrument, capacity, unit, stage, ceghix, surcharge, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(table, POINT, instrument, start, end, capacity, unit, stage, ceghix, surcharge)


@pytest.mark.parametrize("text", [None, "", "  ", "0"])
def test_blank_or_zero_surcharge_changes_nothing(text):
    plain = guarantee_for(TABLE, fee.QUARTER, "10", "kWh/h", BOOKED, "99", year=2026, quarter=4)
    result = guarantee_with_surcharge(TABLE, fee.QUARTER, "10", "kWh/h", BOOKED, "99", text, year=2026, quarter=4)
    assert result.surcharge == 0
    assert (result.capacity_fee, result.capacity_fee_guarantee, result.gfon_fee, result.gfon_fee_guarantee) == \
        (plain.capacity_fee, plain.capacity_fee_guarantee, plain.gfon_fee, plain.gfon_fee_guarantee)


def test_quarter_surcharge_raises_the_capacity_fee_and_its_guarantee_not_the_gfon():
    # 10 kWh/h x 300 = 3,000.00 + 15% = 3,450.00, invoiced 1,150.00 a month; two months 2,300.00.
    result = guarantee_with_surcharge(TABLE, fee.QUARTER, "10", "kWh/h", BOOKED, "99", "15", year=2026, quarter=4)
    assert result.surcharge == 15
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (345000, 230000)
    assert [line.amount for line in result.fee.invoice] == [115000] * 3
    assert (result.gfon_fee, result.gfon_fee_guarantee) == (1877, 1265)
    assert result.total_guarantee == 231265


def test_surcharge_at_auction_and_for_a_month():
    # 10 kWh/h x 100 = 1,000.00 + 12.5% = 1,125.00; a month guarantees the whole fee.
    result = guarantee_with_surcharge(TABLE, fee.MONTH, "10", "kWh/h", AUCTION, None, "12,5", year=2026, month=2)
    assert (result.capacity_fee, result.capacity_fee_guarantee, result.total_guarantee) == (112500, 112500, 112500)


def test_surcharge_invoice_adds_up_after_rounding():
    # 1 kWh/h x 300 = 300.00 + 0.01% = 300.03, split 100.01 + 100.01 + 100.01.
    result = guarantee_with_surcharge(TABLE, fee.QUARTER, "1", "kWh/h", AUCTION, None, "0.01", year=2026, quarter=4)
    assert result.capacity_fee == 30003
    assert sum(line.amount for line in result.fee.invoice) == 30003
    assert result.capacity_fee_guarantee == 20002


@pytest.mark.parametrize("text", ["-1", "abc"])
def test_surcharge_must_be_zero_or_more(text):
    result = guarantee_with_surcharge(TABLE, fee.MONTH, "10", "kWh/h", BOOKED, "30", text, year=2026, month=2)
    assert result == fee.FeeError(guarantee.SURCHARGE_MESSAGE)


# --- Gasunie Transport Services rule (Transmission Code Gas TSO, Annex 1 B1.5) ------------------

GTS_EIC = "21Z0019743987060"
GTS_EXIT = Point(GTS, "Test point", "NL>DE", GTS_EIC, EXIT)
GTS_TABLE = make_table(  # Year 1000, quarters 300, months 100, days 4 EUR per kWh/h, from 1 October 2025 on
    make_row(eic=GTS_EIC, direction="Exit", operator=GTS, currency="EUR", unit="kWh/h", valid_to=None),
)


def gts_for(instrument, capacity="10", surcharge=None, **selection):
    start, end = fee.resolve_period(instrument, **selection)
    return calculate_guarantee(GTS_TABLE, GTS_EXIT, instrument, start, end, capacity, "kWh/h", None, None, surcharge)


def test_gts_quarter_is_three_times_its_dearest_month():
    # 10 kWh/h x 300 = 3,000.00, split by days 1,010.87 / 978.26 / 1,010.87; 3 x 1,010.87 = 3,032.61.
    result = gts_for(fee.QUARTER, year=2026, quarter=4)
    assert [line.amount for line in result.fee.invoice] == [101087, 97826, 101087]
    assert btg_amounts(result) == (300000, None, None, 303261, None, None, None, 303261)
    assert result.currency == "EUR"


def test_gts_gas_year_takes_three_of_its_dearest_months_not_twelve():
    # 10 kWh/h x 1,000 = 10,000.00 over 365 days; the dearest lines are the 31-day months, 849.32 each.
    result = gts_for(fee.GAS_YEAR, gas_year=2026)
    assert max(line.amount for line in result.fee.invoice) == 84932
    assert (result.capacity_fee, result.capacity_fee_guarantee, result.total_guarantee) == (1000000, 254796, 254796)


@pytest.mark.parametrize("instrument, selection, fee_", [
    (fee.MONTH, dict(year=2026, month=11), 100000),
    (fee.DAY, dict(day=date(2026, 12, 5)), 4000),
])
def test_gts_month_and_day_take_their_whole_fee(instrument, selection, fee_):
    # Shorter than three months: in proportion to the months, so 1 x the one invoice line.
    assert btg_amounts(gts_for(instrument, **selection)) == (fee_, None, None, fee_, None, None, None, fee_)


def test_gts_surcharge_raises_the_dearest_month():
    # 3,000.00 + 10% = 3,300.00, split 1,111.96 / 1,076.08 / 1,111.96; 3 x 1,111.96 = 3,335.88.
    result = gts_for(fee.QUARTER, surcharge="10", year=2026, quarter=4)
    assert [line.amount for line in result.fee.invoice] == [111196, 107608, 111196]
    assert (result.capacity_fee, result.capacity_fee_guarantee) == (330000, 333588)


def test_gts_figures_of_the_spec(real):
    table, _ = real
    catalog = points.build_catalog(table)

    def gts(flow, instrument, capacity="100000", unit="kWh/h", surcharge=None, **selection):
        point = next(p for p in catalog.singles_of(GTS) if p.flow == flow)
        start, end = fee.resolve_period(instrument, **selection)
        r = calculate_guarantee(table, point, instrument, start, end, capacity, unit, None, None, surcharge)
        return r.currency, r.capacity_fee, r.capacity_fee_guarantee, r.vat, r.total_guarantee

    assert [p.flow for p in catalog.singles_of(GTS)] == ["DE>NL", "NL>DE"]
    assert gts("DE>NL", fee.QUARTER, year=2026, quarter=4) == ("EUR", 20058950, 20276982, None, 20276982)
    assert gts("DE>NL", fee.GAS_YEAR, gas_year=2026) == ("EUR", 55453892, 14680170, None, 14680170)
    assert gts("DE>NL", fee.QUARTER, year=2027, quarter=1) == ("EUR", 25035912, 25870443, None, 25870443)
    assert gts("DE>NL", fee.MONTH, year=2027, month=1) == ("EUR", 11956743, 11956743, None, 11956743)
    assert gts("DE>NL", fee.DAY, day=date(2026, 12, 5)) == ("EUR", 406625, 406625, None, 406625)
    assert gts("NL>DE", fee.QUARTER, year=2026, quarter=4) == ("EUR", 17203860, 17390859, None, 17390859)



def test_gts_exposure_counts_only_the_gas_year_of_the_month():
    # Gas year 2026/27 (2,547.96), Q4 2026 (3,032.61), September 2027 (1,000.00) and gas year 2027/28.
    results = [gts_for(fee.GAS_YEAR, gas_year=2026), gts_for(fee.QUARTER, year=2026, quarter=4),
               gts_for(fee.MONTH, year=2027, month=9), gts_for(fee.GAS_YEAR, gas_year=2027)]
    december = guarantee.gts_exposure(results, (2026, 12))
    assert (december.gas_year, december.rows, december.exposure) == (2026, 3, 254796 + 303261 + 100000)
    october = guarantee.gts_exposure(results, (2027, 10))
    assert (october.gas_year, october.rows, october.exposure) == (2027, 1, results[3].total_guarantee)
    september = guarantee.gts_exposure(results, (2027, 9))  # still gas year 2026/27
    assert september.gas_year == 2026 and september.rows == 3
    assert guarantee.gts_exposure(results, (2025, 11)).exposure == 0
