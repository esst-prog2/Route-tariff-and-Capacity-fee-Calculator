"""Runs the real Streamlit script headlessly against the synthetic sample."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import guarantee, tariffs

from .helpers import corridor_points, make_frame, make_row

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def start_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def frames(at):
    return [element.value for element in at.dataframe]


def route_line(at) -> str:
    return next(m.value for m in at.markdown if m.value.startswith("**Route:**")).removeprefix("**Route:** ")


def add_point(at, name):
    """Choose the next border point by name from the Next point list."""
    options = at.selectbox(key="route_next").options
    at.selectbox(key="route_next").select(next(o for o in options if o.startswith(name + " ("))).run()
    assert not at.exception, [e.value for e in at.exception]


def choose_route(at, begin, *names):
    at.selectbox(key="route_begin").select(begin).run()
    if not at.button(key="route_clear").disabled:  # same beginning: the route was not cleared
        at.button(key="route_clear").click().run()
    for name in names:
        add_point(at, name)


def start_single_side() -> AppTest:
    """The app with tab 2 switched to the Single side booking type."""
    at = start_app()
    at.radio(key="fee_booking").set_value("Single side").run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def capacity_in_kwh_d(at):
    """Tab 2's capacity box with the unit switched to kWh/d, the unit the hand-worked figures use."""
    at.selectbox(key="fee_capacity_unit").select("kWh/d")
    return at.text_input(key="fee_capacity")


# --- shell -----------------------------------------------------------------------------------

def test_all_tabs_render_with_the_sample_loaded():
    at = start_app()
    assert [tab.label for tab in at.tabs] == [
        "Route Tariff Calculator", "Capacity Fee Calculator", "Bank Guarantee Calculator"]
    assert at.radio(key="fee_booking").options == ["Bundled", "Single side", "LNG entry"]
    assert at.radio(key="fee_booking").value == "Bundled"
    assert "tariffs_sample.xlsx" in at.sidebar.caption[0].value


# --- tab 1 ------------------------------------------------------------------------------------

def test_tab1_has_a_beginning_dropdown_a_next_point_list_and_no_tso_dropdown():
    at = start_app()
    assert at.selectbox(key="route_begin").options == [
        "AT", "BG", "CR", "CZ", "DE", "GR", "HU", "IT", "NL", "PL", "RO", "RS", "SI", "SK", "UA"]
    assert at.selectbox(key="route_begin").value == "BG"
    assert route_line(at) == "BG > Kireevo/Zaychar > RS > Kiskundorozsma 2 > HU"
    assert not {"route_end_country", "route_tso", "route_entry", "route_exit"} & {s.key for s in at.selectbox}


def test_tab1_lists_the_bg_to_hu_points_in_route_order():
    at = start_app()
    point_table = frames(at)[0]
    assert point_table["TSO"].tolist() == ["Bulgartransgaz", "Gastrans", "Gastrans", "FGSZ"]
    assert point_table["Point"].tolist() == [
        "Kireevo/Zaychar (BG>RS)", "Kireevo/Zaychar (BG>RS)", "Kiskundorozsma 2 (RS>HU)", "Kiskundorozsma 2 (RS>HU)",
    ]
    assert point_table["Direction"].tolist() == ["Exit", "Entry", "Exit", "Entry"]
    assert point_table["Capacity type"].tolist() == ["Firm"] * 4
    assert not any("Interruptible" in w.value for w in at.warning)


def test_tab1_flags_interruptible_points_on_hu_to_bg():
    at = start_app()
    choose_route(at, "HU", "Kiskundorozsma 2", "Kireevo/Zaychar")
    point_table = frames(at)[0]
    assert point_table["Capacity type"].tolist() == ["Interruptible", "Interruptible", "Interruptible", "Firm"]
    assert any("Interruptible" in w.value and "interrupt it" in w.value for w in at.warning)


def test_tab1_is_one_point_table_with_products_and_eur_per_mwh():
    at = start_app()
    assert at.text_input(key="route_rate_HUF").value == ""  # starts blank
    tables = frames(at)
    assert len(tables) == 2  # points and details; no per-TSO tables, no summary, no route total without a rate
    point_table = tables[0]
    assert list(point_table.columns) == [
        "#", "TSO", "Point", "EIC", "Direction", "Capacity type", "Products", "EUR/MWh",
    ]
    assert point_table["Products"][1] == point_table["Products"][2]  # the two Gastrans points share products
    eur = point_table["EUR/MWh"].tolist()
    assert eur[3] == "" and all(value != "" for value in eur[:3])  # FGSZ waits for the rate
    assert any("Enter today's HUF per EUR rate" in info.value for info in at.info)
    assert not any(isinstance(c, str) and ("per kWh" in c or "HUF" in c) for t in tables for c in t.columns)

    at.text_input(key="route_rate_HUF").set_value("400").run()
    assert not at.exception
    point_table, route_total, _ = frames(at)
    assert route_total[""].tolist()[0] == "Cheapest combination"
    assert "All daily" not in route_total[""].tolist()
    for value in [*point_table["EUR/MWh"], *route_total["EUR/MWh"]]:
        assert len(value.split(".")[1]) == 4
    assert sum(Decimal(v) for v in point_table["EUR/MWh"]) == pytest.approx(
        Decimal(route_total["EUR/MWh"][0]), abs=Decimal("0.0003"))  # cells are rounded separately
    assert any("at 1 EUR = 400 HUF" in caption.value for caption in at.caption)


def test_tab1_route_without_hu_has_no_fx_box():
    at = start_app()
    at.button(key="route_remove_last").click().run()  # BG > Kireevo/Zaychar > RS
    assert not at.exception
    assert "route_rate_HUF" not in [t.key for t in at.text_input]
    point_table, route_total, _ = frames(at)
    assert "" not in point_table["EUR/MWh"].tolist()
    assert route_total[""].tolist()[0] == "Cheapest combination"


def test_tab1_invalid_rate_shows_a_message_and_no_route_total():
    at = start_app()
    at.text_input(key="route_rate_HUF").set_value("abc").run()
    assert any("positive number" in warning.value for warning in at.warning)
    assert len(frames(at)) == 2 and frames(at)[0]["EUR/MWh"].tolist()[3] == ""


def test_tab1_shows_over_booking_for_q4_minus_its_edge_days():
    at = start_app()
    assert not any("Over-booking" in info.value for info in at.info)  # the default period is exact quarters/months
    at.date_input(key="route_start").set_value(date(2026, 10, 2))
    at.date_input(key="route_end").set_value(date(2026, 12, 30)).run()
    assert not at.exception
    assert frames(at)[0]["Products"].tolist() == ["Q4 2026 (+2 days)"] * 4
    assert any("Over-booking" in info.value and "FGSZ 2 day(s)" in info.value for info in at.info)


def test_tab1_saving_is_against_the_next_shorter_products():
    at = start_app()
    at.text_input(key="route_rate_HUF").set_value("400").run()
    route_total = frames(at)[1]
    labels = route_total[""].tolist()
    assert labels[0] == "Cheapest combination" and labels[2] == "Saving"
    assert labels[1] in ("Without yearly products", "Without quarterly products", "Without monthly products",
                         "Next shorter products")
    cheapest, comparison, saving = (Decimal(v) for v in route_total["EUR/MWh"])
    assert saving == pytest.approx(comparison - cheapest, abs=Decimal("0.0002")) and saving >= 0


def test_tab1_daily_only_has_no_saving_line():
    at = start_app()
    at.text_input(key="route_rate_HUF").set_value("400")
    at.date_input(key="route_start").set_value(date(2026, 12, 1))
    at.date_input(key="route_end").set_value(date(2026, 12, 1)).run()
    assert not at.exception
    assert all(text.startswith("daily ") for text in frames(at)[0]["Products"])
    assert frames(at)[1][""].tolist() == ["Cheapest combination"]


def test_tab1_details_list_tariff_used_per_point_and_product():
    at = start_app()
    assert [e.label for e in at.expander if not e.label.startswith("How ")] == ["Details"]  # tab 3 has its own
    assert not at.expander[0].proto.expanded  # closed until opened
    details = frames(at)[-1]
    assert list(details.columns) == ["TSO", "Point", "Direction", "Dates", "Product", "Tariff used", "Tariff"]
    assert set(details["Point"]) == set(frames(at)[0]["Point"])
    assert all(text.startswith("from ") for text in details["Tariff used"])
    units = {"FGSZ": " HUF per kWh/h", "Gastrans": " EUR per kWh/h", "Bulgartransgaz": " EUR per kWh/d"}
    for tso, product, tariff in zip(details["TSO"], details["Product"], details["Tariff"]):
        assert tariff.endswith(units[tso] + (" per day" if product == "daily" else ""))


def test_tab1_same_country_is_not_possible():
    at = start_app()
    add_point(at, "Kiskundorozsma 2")  # from HU back into RS
    assert any(w.value == "Not possible: the route would enter RS a second time." for w in at.warning)
    assert route_line(at) == "BG > Kireevo/Zaychar > RS > Kiskundorozsma 2 > HU"


def test_tab1_end_before_start_is_a_message():
    at = start_app()
    at.date_input(key="route_end").set_value(date(2026, 9, 1)).run()
    assert not at.exception
    assert any("invalid" in error.value for error in at.error)
    assert frames(at) == []


def test_tab1_period_before_the_bulgartransgaz_eur_rows_says_no_tariff():
    at = start_app()
    at.date_input(key="route_start").set_value(date(2025, 12, 1))
    at.date_input(key="route_end").set_value(date(2026, 1, 15)).run()
    assert not at.exception
    assert any("No tariff" in e.value and "Bulgartransgaz Kireevo/Zaychar (BG>RS)" in e.value for e in at.error)


# --- tab 2 ----------------------------------------------------------------------------------------

def test_tab2_offers_the_selected_tsos_points_and_four_instruments():
    at = start_single_side()
    labels = at.selectbox(key="fee_point_FGSZ").options
    assert len(labels) == 14 and len(set(labels)) == 14
    assert "Csanádpalota RO>HU (21Z000000000236Q)" in labels and "Csanádpalota HU>RO (21Z000000000236Q)" in labels
    assert "Kiskundorozsma 2 HU>RS (21Z000000000505P) - Interruptible" in labels
    assert "Mosonmagyaróvár HU>AT (21Z000000000003C) - Interruptible" in labels
    assert at.selectbox(key="fee_instrument").options == ["Gas year", "Quarter", "Month", "Day"]


def test_tab2_points_follow_the_tso():
    at = start_single_side()
    at.selectbox(key="fee_tso").select("Gastran").run()
    assert not at.exception
    labels = at.selectbox(key="fee_point_Gastran").options
    assert len(labels) == 4
    assert [label for label in labels if label.endswith(" - Interruptible")] == [
        "Kiskundorozsma 2 HU>RS (21Z000000000505P) - Interruptible",
        "Kireevo/Zaychar RS>BG (58Z-000000007-KZ) - Interruptible",
    ]
    at.selectbox(key="fee_tso").select("BGTRGAZ").run()
    assert len(at.selectbox(key="fee_point_BGTRGAZ").options) == 13


def test_tab2_demo_run_matches_the_hand_calculation():
    at = start_single_side()
    assert "positive number" in at.warning[0].value  # blank capacity: message, no result
    capacity_in_kwh_d(at).set_value("50000").run()
    assert not at.exception
    assert at.selectbox(key="fee_point_FGSZ").value.fee_label().startswith("Kiskundorozsma 2 RS>HU")
    assert at.selectbox(key="fee_q_year").value == 2026 and at.selectbox(key="fee_quarter").value == 4
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Total cost (HUF)"] == "1,565,115"
    assert metrics["Capacity (kWh/h)"] == "2083.33"
    invoice = frames(at)[-1]
    assert invoice["Amount (HUF)"].tolist() == ["521,705", "521,705", "521,705", "1,565,115"]  # 1,565,115 / 3
    assert invoice["Month"].tolist() == ["2026-10", "2026-11", "2026-12", "Total"]
    assert any("FGSZ invoices each month as 1/3 of the quarter" in c.value for c in at.caption)


def test_tab2_capacity_can_be_typed_in_kwh_h():
    at = start_single_side()
    assert at.selectbox(key="fee_capacity_unit").value == "kWh/h"  # the default
    assert at.selectbox(key="fee_capacity_unit").options == ["kWh/h", "kWh/d"]
    at.text_input(key="fee_capacity").set_value("2000").run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Capacity (kWh/h)"] == "2000.00"
    assert metrics["Total cost (HUF)"] == "1,502,511"  # 2000 x 751.255428 = 1,502,510.86


def test_tab2_labels_follow_the_currency_and_unit():
    at = start_single_side()
    capacity_in_kwh_d(at).set_value("50000")
    at.selectbox(key="fee_tso").select("BGTRGAZ").run()
    labels = at.selectbox(key="fee_point_BGTRGAZ").options
    at.selectbox(key="fee_point_BGTRGAZ").select_index(labels.index("Kireevo/Zaychar BG>RS (58Z-000000007-KZ)")).run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Capacity (kWh/d)"] == "50000.00"
    assert metrics["Total cost (EUR)"] == "12,110.87"
    invoice = frames(at)[-1]
    amounts = [Decimal(v.replace(",", "")) for v in invoice["Amount (EUR)"]]
    assert sum(amounts[:-1]) == amounts[-1]
    assert any("rounded to cents" in c.value for c in at.caption)


def test_tab2_interruptible_point_says_so():
    at = start_single_side()
    capacity_in_kwh_d(at).set_value("50000")
    labels = at.selectbox(key="fee_point_FGSZ").options
    at.selectbox(key="fee_point_FGSZ").select_index(
        labels.index("Kiskundorozsma 2 HU>RS (21Z000000000505P) - Interruptible")).run()
    assert not at.exception
    assert any("Interruptible" in w.value for w in at.warning)


@pytest.mark.parametrize("instrument,lines", [("gas_year", 12 + 1), ("quarter", 3 + 1), ("month", 1 + 1), ("day", 1 + 1)])
def test_tab2_every_instrument_produces_an_invoice_that_sums_to_the_total(instrument, lines):
    at = start_single_side()
    capacity_in_kwh_d(at).set_value("50000")
    at.selectbox(key="fee_instrument").select(instrument).run()
    assert not at.exception, [e.value for e in at.exception]
    invoice = frames(at)[-1]
    assert len(invoice) == lines
    amounts = [int(v.replace(",", "")) for v in invoice["Amount (HUF)"]]
    assert sum(amounts[:-1]) == amounts[-1]


def test_tab2_invalid_capacity_is_a_message():
    at = start_single_side()
    at.text_input(key="fee_capacity").set_value("abc").run()
    assert any("positive number" in w.value for w in at.warning)
    assert [m.label for m in at.metric] == []


def test_tab2_has_no_fx_input():
    at = start_single_side()
    assert [t.key for t in at.text_input if not t.key.startswith("guar_")] == ["route_rate_HUF", "fee_capacity"]


# --- tab 2 booking types and bundles (real tariff file) -------------------------------------------

@pytest.fixture
def real_app(monkeypatch):
    monkeypatch.setenv(tariffs.PATH_ENV_VAR, str(tariffs.DEFAULT_PATH))
    return start_app()


def test_tab2_booking_type_changes_the_dropdowns(real_app):
    at = real_app
    keys = lambda: {s.key for s in at.selectbox}
    assert "fee_bundle" in keys() and "fee_tso" not in keys()
    assert len(at.selectbox(key="fee_bundle").options) == 43
    at.radio(key="fee_booking").set_value("Single side").run()
    assert {"fee_tso", "fee_point_FGSZ"} <= keys() and "fee_bundle" not in keys()
    assert len(at.selectbox(key="fee_tso").options) == 21
    at.selectbox(key="fee_tso").select("BGTRGAZ").run()
    assert len(at.selectbox(key="fee_point_BGTRGAZ").options) == 13
    at.radio(key="fee_booking").set_value("LNG entry").run()
    assert not at.exception
    assert "fee_tso" not in keys() and len(at.selectbox(key="fee_lng").options) == 14


def test_tab2_bundle_shows_both_sides_and_waits_for_the_rate(real_app):
    at = real_app
    assert at.selectbox(key="fee_bundle").value.label() == "Mosonmagyaróvár AT>HU (Gas Connect Austria + FGSZ)"
    capacity_in_kwh_d(at).set_value("50,000").run()
    assert not at.exception, [e.value for e in at.exception]
    totals = [m.value for m in at.metric if m.label.startswith("Total cost")]
    assert totals == ["2,605.83", "782,558"]
    invoices = frames(at)[-2:]
    assert invoices[0]["Amount (EUR)"].tolist() == ["868.61", "868.61", "868.61", "2,605.83"]
    assert invoices[1]["Amount (HUF)"].tolist() == ["260,853", "260,853", "260,852", "782,558"]
    assert [t.key for t in at.text_input if t.key.startswith("fee_rate_")] == ["fee_rate_HUF"]
    assert any("HUF per EUR rate" in i.value for i in at.info)
    assert "Bundle total (EUR)" not in [m.label for m in at.metric]


def test_tab2_bundle_total_after_the_rate(real_app):
    at = real_app
    capacity_in_kwh_d(at).set_value("50000").run()  # the rate box appears with a result
    at.text_input(key="fee_rate_HUF").set_value("395.5").run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Bundle total (EUR)"] == "4,584.48"
    assert any("at 1 EUR = 395.5 HUF" in c.value for c in at.caption)


def test_tab2_bundle_with_both_sides_in_eur_has_no_rate_box(real_app):
    at = real_app
    options = at.selectbox(key="fee_bundle").options
    at.selectbox(key="fee_bundle").select_index(
        options.index("Kulata/Sidirokastron BG>GR (Bulgartransgaz + DESFA)"))
    capacity_in_kwh_d(at).set_value("50000").run()
    assert not at.exception
    assert not [t for t in at.text_input if t.key.startswith("fee_rate_")]
    assert "Bundle total (EUR)" in [m.label for m in at.metric]


def test_tab2_lng_entry_has_no_fx(real_app):
    at = real_app
    at.radio(key="fee_booking").set_value("LNG entry").run()
    capacity_in_kwh_d(at).set_value("50000").run()
    assert not at.exception
    assert [t.key for t in at.text_input if not t.key.startswith("guar_")] == ["route_rate_HUF", "fee_capacity"]
    assert len([m for m in at.metric if m.label.startswith("Total cost")]) == 1


def test_tab2_gas_year_shows_both_tariffs_and_splits_the_invoice(real_app):
    at = real_app
    at.radio(key="fee_booking").set_value("Single side").run()
    at.selectbox(key="fee_tso").select("GCA").run()
    options = at.selectbox(key="fee_point_GCA").options
    at.selectbox(key="fee_point_GCA").select_index(options.index("Mosonmagyaróvár AT>HU (21Z000000000003C)"))
    at.selectbox(key="fee_instrument").select("gas_year").run()
    at.selectbox(key="fee_gas_year").select(2026)
    capacity_in_kwh_d(at).set_value("50000").run()
    assert not at.exception, [e.value for e in at.exception]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Price (Year, EUR per kWh/h)"] == "3.9700 / 4.1000"
    assert metrics["Total cost (EUR)"] == "8,473.96"
    assert any("from 2026-01-01 for 2026-10-01 to 2026-12-31" in c.value for c in at.caption)
    invoice = frames(at)[-1]
    assert invoice["Amount (EUR)"].tolist()[:4] == ["689.24", "689.24", "689.24", "711.81"]
    assert invoice["Amount (EUR)"].tolist()[-1] == "8,473.96"


def test_tab2_repeated_tariff_is_shown_once(real_app):
    at = real_app
    at.radio(key="fee_booking").set_value("Single side").run()
    at.selectbox(key="fee_tso").select("EUSTR").run()
    options = at.selectbox(key="fee_point_EUSTR").options
    at.selectbox(key="fee_point_EUSTR").select_index(options.index("Balassagyarmat SK>HU (21Z000000000358C)"))
    at.selectbox(key="fee_instrument").select("gas_year").run()
    at.selectbox(key="fee_gas_year").select(2025)
    capacity_in_kwh_d(at).set_value("50000").run()
    assert not at.exception, [e.value for e in at.exception]
    assert {m.label: m.value for m in at.metric}["Price (Year, EUR per kWh/h)"] == "8.7600 / 9.6360"


def test_tab1_shows_the_route_map():
    at = start_app()
    charts = at.get("vega_lite_chart")
    assert len(charts) == 1


def test_tab1_next_point_follows_the_route():
    at = start_app()
    at.button(key="route_remove_last").click().run()
    assert route_line(at) == "BG > Kireevo/Zaychar > RS"
    assert at.selectbox(key="route_next").label == "Next point (from RS)"
    assert at.selectbox(key="route_next").options == ["Kireevo/Zaychar (BG - RS)", "Kiskundorozsma 2 (HU - RS)"]
    add_point(at, "Kiskundorozsma 2")
    assert route_line(at) == "BG > Kireevo/Zaychar > RS > Kiskundorozsma 2 > HU"
    assert at.selectbox(key="route_next").value is None  # ready for the next choice


def test_tab1_remove_last_and_clear():
    at = start_app()
    at.button(key="route_remove_last").click().run()
    assert route_line(at) == "BG > Kireevo/Zaychar > RS"
    at.button(key="route_clear").click().run()
    assert route_line(at) == "BG"
    assert any("first border point" in i.value for i in at.info)
    assert frames(at) == []


def test_tab1_changing_the_beginning_clears_the_route():
    at = start_app()
    at.selectbox(key="route_begin").select("HU").run()
    assert route_line(at) == "HU" and frames(at) == []
    assert at.selectbox(key="route_next").label == "Next point (from HU)"


def test_tab1_point_not_on_the_current_country_is_refused():
    at = start_app()
    at.selectbox(key="route_begin").select("BG").run()
    assert not any(o.startswith("Vyrava") for o in at.selectbox(key="route_next").options)  # not even offered


def test_tab1_several_currencies_on_a_route(real_app):
    at = real_app
    choose_route(at, "BG", "Ruse/Giurgiu", "Csanádpalota")
    assert route_line(at) == "BG > Ruse/Giurgiu > RO > Csanádpalota > HU"
    assert [t.key for t in at.text_input if t.key.startswith("route_rate_")] == ["route_rate_RON", "route_rate_HUF"]
    at.text_input(key="route_rate_RON").set_value("5").run()
    eur = frames(at)[0]["EUR/MWh"].tolist()
    assert eur[3] == "" and all(value != "" for value in eur[:3])
    assert any("Enter today's HUF per EUR rate" in i.value for i in at.info)
    at.text_input(key="route_rate_HUF").set_value("400").run()
    assert frames(at)[1][""].tolist()[0] == "Cheapest combination"
    assert any("at 1 EUR = 5 RON; at 1 EUR = 400 HUF" in c.value for c in at.caption)


def test_tab1_all_eur_route_has_no_rate_box(real_app):
    at = real_app
    choose_route(at, "AT", "Tarvisio/Arnoldstein")
    assert not [t for t in at.text_input if t.key.startswith("route_rate_")]
    assert frames(at)[1][""].tolist()[0] == "Cheapest combination"
    assert frames(at)[0]["TSO"].tolist() == ["Trans Austria Gasleitung", "Snam Rete Gas"]


def test_real_file_is_the_default_and_tab1_still_prices_bg_to_hu(monkeypatch):
    monkeypatch.delenv(tariffs.PATH_ENV_VAR)
    at = start_app()
    assert "tariffs_real.xlsx" in at.sidebar.caption[0].value
    point_table = frames(at)[0]
    assert point_table["TSO"].tolist() == ["Bulgartransgaz", "Gastrans", "Gastrans", "FGSZ"]
    assert not at.error


# --- 7.5 validation messages ------------------------------------------------------------------------------

def test_a_file_without_a_required_column_shows_a_plain_message(tmp_path, monkeypatch):
    broken = tmp_path / "broken.xlsx"
    make_frame(make_row()).drop(columns=["Q1_Jan"]).to_excel(broken, sheet_name="Capacity_fee", index=False)
    monkeypatch.setenv(tariffs.PATH_ENV_VAR, str(broken))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert any("Q1_Jan" in error.value for error in at.error)
    assert len(at.tabs) == 0  # nothing to calculate with


def test_excluded_rows_are_reported_but_the_app_still_works(tmp_path, monkeypatch):
    path = tmp_path / "partial.xlsx"
    formats = {"FGSZ": {}, "Gastran": {"currency": "EUR"}, "BGTRGAZ": {"currency": "EUR", "unit": "kWh/d"}}
    make_frame(
        *[make_row(eic=p.eic, direction=p.direction, operator=p.tso, name=p.cleaned_name, valid_from="2026-10-01", valid_to=None,
                   **formats[p.tso])
          for p in corridor_points("BG", "HU")],
        make_row(eic="BADROW", name="Bad", prices={"D_Dec": None}),
    ).to_excel(path, sheet_name="Capacity_fee", index=False)
    monkeypatch.setenv(tariffs.PATH_ENV_VAR, str(path))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("excluded" in expander.label for expander in at.sidebar.expander)
    assert len(at.tabs) == 3


def test_a_point_without_a_flow_in_its_name_is_listed_in_the_sidebar(tmp_path, monkeypatch):
    path = tmp_path / "unnamed.xlsx"
    formats = {"FGSZ": {}, "Gastran": {"currency": "EUR"}, "BGTRGAZ": {"currency": "EUR", "unit": "kWh/d"}}
    make_frame(
        *[make_row(eic=p.eic, direction=p.direction, operator=p.tso, name=p.cleaned_name, valid_from="2026-10-01", valid_to=None,
                   **formats[p.tso])
          for p in corridor_points("BG", "HU")],
        make_row(eic="21Z000000000236Q", name="Csanádpalota", valid_from="2026-10-01", valid_to=None),
    ).to_excel(path, sheet_name="Capacity_fee", index=False)
    monkeypatch.setenv(tariffs.PATH_ENV_VAR, str(path))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("1 point(s) left out" in expander.label for expander in at.sidebar.expander)
    assert len(at.tabs) == 3


def test_a_border_point_without_a_map_position_is_named_under_the_map(tmp_path, monkeypatch):
    path = tmp_path / "newpoint.xlsx"
    formats = {"FGSZ": {}, "Gastran": {"currency": "EUR"}, "BGTRGAZ": {"currency": "EUR", "unit": "kWh/d"}}
    new_crossing = [  # a HU>RS border point the map has no position for
        make_row(eic="21Z00000000NEW01", direction="Exit", name="Newpoint (HU>RS)", valid_from="2026-10-01", valid_to=None),
        make_row(eic="21Z00000000NEW01", direction="Entry", operator="Gastran", currency="EUR", name="Newpoint (HU>RS)",
                 valid_from="2026-10-01", valid_to=None),
    ]
    make_frame(
        *[make_row(eic=p.eic, direction=p.direction, operator=p.tso, name=p.cleaned_name, valid_from="2026-10-01", valid_to=None,
                   **formats[p.tso])
          for p in corridor_points("BG", "HU")],
        *new_crossing,
    ).to_excel(path, sheet_name="Capacity_fee", index=False)
    monkeypatch.setenv(tariffs.PATH_ENV_VAR, str(path))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Not on the map" in c.value and "Newpoint (HU - RS)" in c.value for c in at.caption)


def test_missing_configured_file_is_a_message(tmp_path, monkeypatch):
    monkeypatch.setenv(tariffs.PATH_ENV_VAR, str(tmp_path / "nope.xlsx"))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert any("not found" in error.value for error in at.error)


# --- tab 3 (real tariff file) -------------------------------------------------------------------

BALASSAGYARMAT_EXIT = "Balassagyarmat SK>HU"


MOSONMAGYAROVAR_EXIT = "Mosonmagyaróvár AT>HU"


def add_booking(at, instrument="quarter", stage="Booked capacity", capacity="100000", unit="kWh/h", ceghix="30",
                surcharge="", tso="Eustream", point_label=BALASSAGYARMAT_EXIT, ote="107.705", czk_rate="24.36",
                bundled=False, **period):
    """Fill in tab 3 for `point_label` (Balassagyarmat SK>HU by default) and press Add to list.
    `period` sets the picker keys without their `guar_` prefix (e.g. q_year=2026, quarter=4).
    The stage and CEGHIX are set only when the TSO asks for them (Eustream), the OTE index and CZK per EUR
    rate only at a NET4GAS exit point, the bundled box only at a Bulgartransgaz point."""
    at.selectbox(key="guar_tso").select(tso).run()
    point = next(s for s in at.selectbox if s.key and s.key.startswith("guar_point_"))
    point.select(next(o for o in point.options if o.startswith(point_label + " ")))
    at.selectbox(key="guar_instrument").select(instrument).run()
    for key, value in period.items():
        widget = at.date_input(key="guar_day") if key == "day" else at.selectbox(key=f"guar_{key}")
        widget.set_value(value)
    at.selectbox(key="guar_capacity_unit").select(unit)
    at.text_input(key="guar_capacity").set_value(capacity)
    at.text_input(key="guar_surcharge").set_value(surcharge)
    if tso == "Eustream":
        at.radio(key="guar_stage").set_value(stage).run()
        if stage == "Booked capacity":
            at.text_input(key="guar_ceghix").set_value(ceghix)
    if "guar_ote" in {t.key for t in at.text_input}:
        at.text_input(key="guar_ote").set_value(ote)
        at.text_input(key="guar_czk_rate").set_value(czk_rate)
    if "guar_bundled" in {c.key for c in at.checkbox}:
        at.checkbox(key="guar_bundled").set_value(bundled)
    at.button(key="guar_add").click().run()
    assert not at.exception, [e.value for e in at.exception]


def guarantee_tables(at):
    """Tab 3's list and total row (the last two tables of the page)."""
    return frames(at)[-2], frames(at)[-1]


def select_rows(at, rows):
    """Select table rows as a browser user would; the test runner does not keep a dataframe's
    selection between runs, so it is set again for the run of the following click."""
    at.session_state["guar_table"] = {"selection": {"rows": rows, "columns": [], "cells": []}}
    at.run()
    at.session_state["guar_table"] = {"selection": {"rows": rows, "columns": [], "cells": []}}


def test_tab3_offers_eustream_and_shows_the_ceghix_box_only_for_booked_capacity(real_app):
    at = real_app
    assert at.selectbox(key="guar_tso").options == [
        "Eustream", "Gas Connect Austria", "FGSZ", "NET4GAS", "Bulgartransgaz", "GASCADE",
        "Gasunie Transport Services"]
    assert at.selectbox(key="guar_tso").value == "EUSTR"
    eustream_points = at.selectbox(key="guar_point_EUSTR").options
    assert "Balassagyarmat SK>HU (21Z000000000358C)" in eustream_points
    assert not any(o.startswith(MOSONMAGYAROVAR_EXIT) or o.startswith("Csanádpalota") for o in eustream_points)
    assert at.radio(key="guar_stage").options == ["Capacity auction", "Booked capacity"]
    assert at.radio(key="guar_stage").value == "Booked capacity"
    assert at.text_input(key="guar_ceghix").value == ""
    assert any(c.value == "Enter the CEGHIX valid on the day before the booking." for c in at.caption)
    assert any(i.value == "Add a booking to start the list." for i in at.info)

    at.radio(key="guar_stage").set_value("Capacity auction").run()
    assert "guar_ceghix" not in {t.key for t in at.text_input}
    assert not any("CEGHIX" in c.value for c in at.caption)


def test_tab3_explains_the_eustream_rule(real_app):
    at = real_app
    expander = next(e for e in at.expander if e.label == "How Eustream calculates the financial guarantee")
    text = " ".join(m.value for m in expander.markdown)
    for phrase in ("two months' payment", "no earlier than two months", "3 calendar days", "bank guarantee",
                   "(CEGHIX + 1) × 0.85 / 100"):
        assert phrase in text


def test_tab3_list_of_the_spec_bookings_and_its_total(real_app):
    at = real_app
    add_booking(at, q_year=2026, quarter=4)
    add_booking(at, instrument="month", capacity="2400000", unit="kWh/d", m_year=2027, month=1)
    add_booking(at, instrument="day", stage="Capacity auction", day=date(2026, 12, 5))
    table, total = guarantee_tables(at)
    assert list(table.columns) == [  # no row has a commodity fee: no Commodity / volume columns
        "TSO", "Network point", "Product", "Capacity", "Stage", "Surcharge (%)", "CEGHIX (EUR/MWh)", "Currency",
        "Capacity fee", "GfON fee", "Capacity fee guarantee", "GfON fee guarantee", "VAT", "Total guarantee",
    ]
    assert table.values.tolist() == [
        ["Eustream", BALASSAGYARMAT_EXIT, "Quarter 2026 Q4", "100,000 kWh/h", "Booked capacity", "–", "30", "EUR",
         "361,344.00", "58,180.80", "240,896.00", "39,208.80", "–", "280,104.80"],
        ["Eustream", BALASSAGYARMAT_EXIT, "Month 2027-01", "2,400,000 kWh/d", "Booked capacity", "–", "30", "EUR",
         "120,456.00", "19,604.40", "120,456.00", "19,604.40", "–", "140,060.40"],
        ["Eustream", BALASSAGYARMAT_EXIT, "Day 2026-12-05", "100,000 kWh/h", "Capacity auction", "–", "–", "EUR",
         "7,896.00", "–", "7,896.00", "–", "–", "7,896.00"],
    ]
    assert total.values.tolist() == [["Total", "EUR", "489,696.00", "77,785.20", "369,248.00", "58,813.20",
                                      "0.00", "428,061.20"]]
    assert "guar_rate_HUF" not in {t.key for t in at.text_input}  # no HUF row, no rate box


def test_tab3_surcharge_raises_the_capacity_fee_and_its_guarantee(real_app):
    # 361,344.00 + 10% = 397,478.40, invoiced 132,492.80 a month; the GfON stays as without a surcharge.
    at = real_app
    assert at.text_input(key="guar_surcharge").value == ""
    add_booking(at, q_year=2026, quarter=4, surcharge="10")
    add_booking(at, instrument="day", stage="Capacity auction", day=date(2026, 12, 5), surcharge="2,5")
    table, total = guarantee_tables(at)
    assert table.iloc[:, 4:].values.tolist() == [
        ["Booked capacity", "10", "30", "EUR", "397,478.40", "58,180.80", "264,985.60", "39,208.80", "–",
         "304,194.40"],
        ["Capacity auction", "2.5", "–", "EUR", "8,093.40", "–", "8,093.40", "–", "–", "8,093.40"],
    ]
    assert total.values.tolist() == [["Total", "EUR", "405,571.80", "58,180.80", "273,079.00", "39,208.80",
                                      "0.00", "312,287.80"]]


def test_tab3_refuses_a_negative_surcharge(real_app):
    at = real_app
    add_booking(at, q_year=2026, quarter=4, surcharge="-5")
    assert any(w.value == "The surcharge must be a percentage of 0 or more." for w in at.warning)
    assert any(i.value == "Add a booking to start the list." for i in at.info)


def test_tab3_gas_year_row(real_app):
    at = real_app
    add_booking(at, instrument="gas_year", capacity="10000", ceghix="40", gas_year=2025)
    table, _ = guarantee_tables(at)
    assert table.iloc[0, 2:].tolist() == [
        "Gas year 2025/26", "10,000 kWh/h", "Booked capacity", "–", "40", "EUR", "91,250.00", "30,528.60",
        "16,060.00", "5,185.68", "–", "21,245.68",
    ]


@pytest.mark.parametrize("capacity, ceghix, message", [
    ("", "30", "Capacity must be a positive number."),
    ("100000", "", "CEGHIX must be a positive number."),
    ("100000", "-1", "CEGHIX must be a positive number."),
])
def test_tab3_invalid_bookings_are_not_added(real_app, capacity, ceghix, message):
    at = real_app
    add_booking(at, capacity=capacity, ceghix=ceghix)
    assert any(w.value == message for w in at.warning)
    assert any(i.value == "Add a booking to start the list." for i in at.info)


def test_tab3_a_period_without_a_tariff_is_not_added(real_app):
    at = real_app
    add_booking(at, q_year=2021, quarter=4)  # the first row starts on 2022-01-01
    assert any(w.value.startswith("No tariff exists for Eustream") for w in at.warning)
    assert at.session_state["guar_rows"] == []


GCA_DAY_NOTE = ("Gas Connect Austria asks no security deposit for day contracts: they are covered by its one-off "
                "activation deposit of EUR 100,000, which is not included in the total.")


def test_tab3_gca_hides_the_stage_and_ceghix_but_keeps_the_surcharge(real_app):
    at = real_app
    at.selectbox(key="guar_tso").select("Gas Connect Austria").run()
    assert "Mosonmagyaróvár AT>HU (21Z000000000003C)" in at.selectbox(key="guar_point_GCA").options
    assert "guar_stage" not in {r.key for r in at.radio}
    assert "guar_ceghix" not in {t.key for t in at.text_input}
    assert at.text_input(key="guar_surcharge").value == ""
    expander = next(e for e in at.expander if e.label == "How Gas Connect Austria calculates the financial guarantee")
    text = " ".join(m.value for m in expander.markdown)
    for phrase in ("first two months", "first three months", "EUR 100,000", "5 working days after"):
        assert phrase in text


def test_tab3_list_with_both_tsos_and_the_gca_day_note(real_app):
    at = real_app
    add_booking(at, q_year=2026, quarter=4)
    add_booking(at, tso="Gas Connect Austria", point_label=MOSONMAGYAROVAR_EXIT, capacity="120000",
                q_year=2026, quarter=4)
    assert not any(c.value == GCA_DAY_NOTE for c in at.caption)  # no GCA day yet
    add_booking(at, tso="Gas Connect Austria", point_label=MOSONMAGYAROVAR_EXIT, instrument="day", capacity="120000",
                day=date(2026, 12, 5))
    table, total = guarantee_tables(at)
    assert table.values.tolist()[1:] == [
        ["Gas Connect Austria", MOSONMAGYAROVAR_EXIT, "Quarter 2026 Q4", "120,000 kWh/h", "–", "–", "–", "EUR",
         "150,096.00", "–", "31,697.16", "100,064.00", "–", "21,016.60", "–", "121,080.60"],
        ["Gas Connect Austria", MOSONMAGYAROVAR_EXIT, "Day 2026-12-05", "120,000 kWh/h", "–", "–", "–", "EUR",
         "2,616.00", "–", "344.53", "–", "–", "–", "–", "–"],
    ]
    assert total.values.tolist() == [["Total", "EUR", "514,056.00", "58,180.80", "32,041.69", "340,960.00", "39,208.80",
                                      "21,016.60", "0.00", "401,185.40"]]
    assert "guar_rate_HUF" not in {t.key for t in at.text_input}
    assert any(c.value == GCA_DAY_NOTE for c in at.caption)


def test_tab3_gca_gas_year_and_surcharge(real_app):
    at = real_app
    add_booking(at, tso="Gas Connect Austria", point_label=MOSONMAGYAROVAR_EXIT, instrument="gas_year",
                capacity="120000", gas_year=2025)
    add_booking(at, tso="Gas Connect Austria", point_label=MOSONMAGYAROVAR_EXIT, capacity="120000", surcharge="10",
                q_year=2026, quarter=4)
    table, _ = guarantee_tables(at)
    assert table.iloc[:, 4:].values.tolist() == [  # no Eustream row: no Stage, CEGHIX or GfON columns
        ["–", "EUR", "421,500.00", "94,057.89", "64,200.00", "0.00", "–", "64,200.00"],
        ["10", "EUR", "165,105.60", "31,697.16", "110,070.40", "21,016.60", "–", "131,087.00"],
    ]


def test_tab3_ceghix_and_gfon_columns_only_with_an_eustream_row(real_app):
    at = real_app
    add_booking(at, tso="Gas Connect Austria", point_label=MOSONMAGYAROVAR_EXIT, capacity="120000",
                q_year=2026, quarter=4)
    add_booking(at, tso="FGSZ", point_label=CSANADPALOTA_EXIT, q_year=2026, quarter=4)
    table, total = guarantee_tables(at)
    assert list(table.columns) == [
        "TSO", "Network point", "Product", "Capacity", "Surcharge (%)", "Currency",
        "Capacity fee", "Commodity / volume fee", "Capacity fee guarantee", "Commodity / volume fee guarantee", "VAT",
        "Total guarantee",
    ]
    assert not {"GfON fee", "GfON fee guarantee"} & set(total.columns)

    add_booking(at, q_year=2026, quarter=4)  # an Eustream booking brings them back
    table, total = guarantee_tables(at)
    assert {"Stage", "CEGHIX (EUR/MWh)", "GfON fee", "GfON fee guarantee"} <= set(table.columns)
    assert table["Stage"].tolist() == ["–", "–", "Booked capacity"]
    assert {"GfON fee", "GfON fee guarantee"} <= set(total.columns)
    assert table["GfON fee"].tolist() == ["–", "–", "58,180.80"]
    assert table["CEGHIX (EUR/MWh)"].tolist() == ["–", "–", "30"]


CSANADPALOTA_EXIT = "Csanádpalota HU>RO"


def test_tab3_fgsz_inputs_and_description(real_app):
    at = real_app
    at.selectbox(key="guar_tso").select("FGSZ").run()
    options = at.selectbox(key="guar_point_FGSZ").options
    assert len(options) == 14
    assert "Csanádpalota HU>RO (21Z000000000236Q)" in options and "Mosonmagyaróvár AT>HU (21Z000000000003C)" in options
    assert "guar_stage" not in {r.key for r in at.radio}
    assert "guar_ceghix" not in {t.key for t in at.text_input}
    assert not any("VAT" in (t.label or "") for t in at.text_input)
    assert at.text_input(key="guar_surcharge").value == ""
    expander = next(e for e in at.expander if e.label == "How FGSZ calculates the financial guarantee")
    text = " ".join(m.value for m in expander.markdown)
    for phrase in ("1/12", "1/3", "29.22 HUF/MWh", "80.05%", "27%", "HUF 10,000,000", "HUF 35,000,000",
                   "60 days after the service period"):
        assert phrase in text


def test_tab3_fgsz_row_eur_and_huf_totals_and_the_combined_eur_total(real_app):
    at = real_app
    add_booking(at, q_year=2026, quarter=4)  # Eustream, 280,104.80 EUR
    add_booking(at, tso="FGSZ", point_label=CSANADPALOTA_EXIT, q_year=2026, quarter=4)
    table, total = guarantee_tables(at)
    assert table.values.tolist()[1] == [
        "FGSZ", CSANADPALOTA_EXIT, "Quarter 2026 Q4", "100,000 kWh/h", "–", "–", "–", "HUF",
        "43,362,631", "–", "6,451,776", "14,454,210", "–", "3,443,098", "4,832,273", "22,729,581",
    ]
    assert total.values.tolist() == [
        ["Total", "EUR", "361,344.00", "58,180.80", "0.00", "240,896.00", "39,208.80", "0.00", "0.00", "280,104.80"],
        ["Total", "HUF", "43,362,631", "0", "6,451,776", "14,454,210", "0", "3,443,098", "4,832,273", "22,729,581"],
    ]
    assert at.text_input(key="guar_rate_HUF").value == ""

    at.text_input(key="guar_rate_HUF").set_value("400").run()
    _, total = guarantee_tables(at)
    combined = total.values.tolist()[-1]
    assert combined[:2] == ["All in EUR (1 EUR = 400 HUF)", "EUR"]
    assert combined[-1] == "336,928.75"  # 280,104.80 + 22,729,581 / 400

    at.text_input(key="guar_rate_HUF").set_value("abc").run()
    _, total = guarantee_tables(at)
    assert len(total) == 2
    assert any(w.value == "The HUF per EUR rate must be a positive number." for w in at.warning)


LANZHOT_EXIT = "Lanžhot CZ>SK"


def test_tab3_net4gas_inputs_and_description(real_app):
    at = real_app
    at.selectbox(key="guar_tso").select("NET4GAS").run()
    options = at.selectbox(key="guar_point_NET4GAS").options
    assert len(options) == 6 and "Lanžhot CZ>SK (21Z000000000061Z)" in options
    assert "guar_stage" not in {r.key for r in at.radio}
    assert "guar_ceghix" not in {t.key for t in at.text_input}
    assert at.text_input(key="guar_surcharge").value == ""
    expander = next(e for e in at.expander if e.label == "How NET4GAS calculates the financial guarantee")
    text = " ".join(m.value for m in expander.markdown)
    for phrase in ("monthly payment", "most expensive month", "Credit Limit", "21%", "90 calendar days"):
        assert phrase in text


def test_tab3_net4gas_variable_part_inputs_only_at_exit_points(real_app):
    at = real_app
    at.selectbox(key="guar_tso").select("NET4GAS").run()
    at.selectbox(key="guar_point_NET4GAS").select("Lanžhot CZ>SK (21Z000000000061Z)").run()
    assert at.text_input(key="guar_ote").value == "" and at.text_input(key="guar_czk_rate").value == ""
    at.text_input(key="guar_capacity").set_value("100000")
    at.button(key="guar_add").click().run()
    assert any(w.value == "The OTE index must be a positive number." for w in at.warning)
    at.text_input(key="guar_ote").set_value("107,705")
    at.button(key="guar_add").click().run()
    assert any(w.value == "The CZK per EUR rate must be a positive number." for w in at.warning)
    assert any(i.value == "Add a booking to start the list." for i in at.info)

    at.selectbox(key="guar_point_NET4GAS").select("Lanžhot SK>CZ (21Z000000000061Z)").run()
    assert not {"guar_ote", "guar_czk_rate"} & {t.key for t in at.text_input}
    at.button(key="guar_add").click().run()
    table, _ = guarantee_tables(at)
    assert "OTE index (EUR/MWh)" not in table.columns and "CZK per EUR" not in table.columns  # no exit row
    assert table["Commodity / volume fee"].tolist() == ["0.00"]
    assert table["Total guarantee"].tolist() == ["382,160.00"]


def test_tab3_net4gas_row_czk_total_and_the_combined_eur_total(real_app):
    at = real_app
    add_booking(at, q_year=2026, quarter=4)  # Eustream, 280,104.80 EUR
    add_booking(at, tso="FGSZ", point_label=CSANADPALOTA_EXIT, q_year=2026, quarter=4)  # 22,729,581 HUF
    add_booking(at, tso="NET4GAS", point_label=LANZHOT_EXIT, q_year=2026, quarter=4)
    table, total = guarantee_tables(at)
    assert table.values.tolist()[2] == [
        "NET4GAS", LANZHOT_EXIT, "Quarter 2026 Q4", "100,000 kWh/h", "–", "–", "–", "107.705", "24.36",
        "CZK", "2,395,536.00", "–", "521,380.43", "798,512.00", "–", "–", "–", "798,512.00",
    ]  # 220,800 MWh x 107.705 x 0.0009 x 24.36 = 521,380.43, shown but not secured
    assert table["OTE index (EUR/MWh)"].tolist()[:2] == ["–", "–"]
    assert [row[:2] for row in total.values.tolist()] == [["Total", "EUR"], ["Total", "HUF"], ["Total", "CZK"]]
    assert total.values.tolist()[2][-1] == "798,512.00"
    assert at.text_input(key="guar_rate_CZK").value == ""

    at.text_input(key="guar_rate_HUF").set_value("400").run()
    _, total = guarantee_tables(at)
    assert len(total) == 3  # the CZK rate is still missing: no combined row

    at.text_input(key="guar_rate_CZK").set_value("25").run()
    _, total = guarantee_tables(at)
    combined = total.values.tolist()[-1]
    assert combined[:2] == ["All in EUR (1 EUR = 400 HUF = 25 CZK)", "EUR"]
    assert combined[-1] == "368,869.23"  # 280,104.80 + 22,729,581 / 400 + 798,512.00 / 25

    at.text_input(key="guar_rate_CZK").set_value("abc").run()
    _, total = guarantee_tables(at)
    assert len(total) == 3
    assert any(w.value == "The CZK per EUR rate must be a positive number." for w in at.warning)


KULATA_EXIT = "Kulata/Sidirokastron BG>GR"


def test_tab3_bulgartransgaz_inputs_and_description(real_app):
    at = real_app
    at.selectbox(key="guar_tso").select("Bulgartransgaz").run()
    options = at.selectbox(key="guar_point_BGTRGAZ").options
    assert len(options) == 13 and "Kulata/Sidirokastron BG>GR (21Z000000000020C)" in options
    assert at.checkbox(key="guar_bundled").value is False
    assert any(c.value == "Bundled capacity (Regulation (EU) 2017/459): only half of the auction premium counts in "
               "the guarantee." for c in at.caption)
    assert "guar_stage" not in {r.key for r in at.radio}
    assert not {"guar_ceghix", "guar_ote", "guar_czk_rate"} & {t.key for t in at.text_input}
    expander = next(e for e in at.expander if e.label == "How Bulgartransgaz calculates the financial guarantee")
    text = " ".join(m.value for m in expander.markdown)
    for phrase in ("6%", "25%", "70%", "100%", "half of the auction premium", "EUR 2,500"):
        assert phrase in text

    at.selectbox(key="guar_tso").select("FGSZ").run()
    assert "guar_bundled" not in {c.key for c in at.checkbox}


def test_tab3_bulgartransgaz_rows_and_the_bundled_column(real_app):
    at = real_app
    add_booking(at, tso="Bulgartransgaz", point_label=KULATA_EXIT, surcharge="10", bundled=True, q_year=2026,
                quarter=4)
    add_booking(at, tso="Bulgartransgaz", point_label=KULATA_EXIT, q_year=2026, quarter=4)
    table, total = guarantee_tables(at)
    assert list(table.columns) == [
        "TSO", "Network point", "Product", "Capacity", "Surcharge (%)", "Bundled", "Currency",
        "Capacity fee", "Capacity fee guarantee", "VAT", "Total guarantee",
    ]  # no commodity fee in a Bulgartransgaz guarantee: the Commodity / volume columns are left out
    assert table.values.tolist() == [
        ["Bulgartransgaz", KULATA_EXIT, "Quarter 2026 Q4", "100,000 kWh/h", "10", "Yes", "EUR",
         "202,685.74", "48,368.19", "9,673.64", "58,041.83"],
        ["Bulgartransgaz", KULATA_EXIT, "Quarter 2026 Q4", "100,000 kWh/h", "–", "No", "EUR",
         "184,259.76", "46,064.94", "9,212.99", "55,277.93"],
    ]
    assert "Commodity / volume fee" not in total.columns
    assert total.values.tolist()[0][-1] == "113,319.76"

    add_booking(at, tso="FGSZ", point_label=CSANADPALOTA_EXIT, q_year=2026, quarter=4)
    table, total = guarantee_tables(at)
    assert table["Bundled"].tolist() == ["Yes", "No", "–"]
    assert table["Commodity / volume fee"].tolist() == ["–", "–", "6,451,776"]  # FGSZ's volume fee brings them back
    assert "Commodity / volume fee guarantee" in total.columns


BRANDOV_EXIT = "VIP Brandov-GASPOOL DE>CZ"


def test_tab3_gascade_inputs_and_description(real_app):
    at = real_app
    at.selectbox(key="guar_tso").select("GASCADE").run()
    assert at.selectbox(key="guar_point_GASCADE").options == [
        "VIP Brandov-GASPOOL CZ>DE (21Z0000000004863)", "VIP Brandov-GASPOOL DE>CZ (21Z0000000004863)"]
    assert at.text_input(key="guar_surcharge").value == ""
    assert "guar_stage" not in {r.key for r in at.radio}
    assert "guar_bundled" not in {c.key for c in at.checkbox}
    assert not {"guar_ceghix", "guar_ote", "guar_czk_rate"} & {t.key for t in at.text_input}
    expander = next(e for e in at.expander if e.label == "How GASCADE calculates the financial guarantee")
    text = " ".join(m.value for m in expander.markdown)
    for phrase in ("Section 36", "past 12 months", "two following months", "one deposit for all GASCADE rows"):
        assert phrase in text


def test_tab3_gascade_rows_and_one_deposit_as_of_a_month(real_app):
    at = real_app
    add_booking(at, tso="GASCADE", point_label=BRANDOV_EXIT, capacity="200000", instrument="gas_year", gas_year=2026)
    add_booking(at, tso="GASCADE", point_label=BRANDOV_EXIT, capacity="450000", instrument="month", m_year=2027,
                month=1)
    at.selectbox(key="guar_gascade_year").set_value(2026)
    at.selectbox(key="guar_gascade_month").set_value(12).run()
    table, total, deposit = frames(at)[-3:]
    assert list(table.columns) == [
        "TSO", "Network point", "Product", "Capacity", "Surcharge (%)", "Currency",
        "Capacity fee", "Capacity fee guarantee", "VAT", "Total guarantee",
    ]
    assert table.values.tolist() == [
        ["GASCADE", BRANDOV_EXIT, "Gas year 2026/27", "200,000 kWh/h", "–", "EUR", "1,449,397.26", "–", "–", "–"],
        ["GASCADE", BRANDOV_EXIT, "Month 2027-01", "450,000 kWh/h", "–", "EUR", "349,227.74", "–", "–", "–"],
    ]
    assert deposit.values.tolist() == [
        ["2026-12", "235,978.09 (2 × 235,978.09 / 2)", "585,551.03", "585,551.03"]]
    assert total.values.tolist() == [["Total", "EUR", "1,798,625.00", "585,551.03", "0.00", "585,551.03"]]

    at.selectbox(key="guar_gascade_month").set_value(9).run()  # before any GASCADE month: only (b)
    _, total, deposit = frames(at)[-3:]
    assert deposit.values.tolist() == [
        ["2026-09", "0.00 (no GASCADE month before)", "235,978.09", "235,978.09"]]
    assert total.values.tolist()[0][-1] == "235,978.09"


def test_tab3_gascade_deposit_section_only_with_a_gascade_row(real_app):
    at = real_app
    add_booking(at, tso="Bulgartransgaz", point_label=KULATA_EXIT, q_year=2026, quarter=4)
    assert "guar_gascade_year" not in {s.key for s in at.selectbox}
    add_booking(at, tso="GASCADE", point_label=BRANDOV_EXIT, q_year=2026, quarter=4)
    assert "guar_gascade_month" in {s.key for s in at.selectbox}
    assert any(c.value == guarantee.GASCADE_DEPOSIT_NOTE for c in at.caption)


def test_tab3_remove_selected_rows_and_clear(real_app):
    at = real_app
    for capacity in ("1000", "2000", "3000"):
        add_booking(at, stage="Capacity auction", capacity=capacity, q_year=2026, quarter=4)
    assert at.button(key="guar_remove").disabled  # nothing selected yet
    select_rows(at, [1])
    at.button(key="guar_remove").click().run()
    table, _ = guarantee_tables(at)
    assert table["Capacity"].tolist() == ["1,000 kWh/h", "3,000 kWh/h"]

    at.button(key="guar_clear").click().run()
    assert at.session_state["guar_rows"] == []
    assert any(i.value == "Add a booking to start the list." for i in at.info)


# --- the shared password ------------------------------------------------------------

def start_locked() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["app_password"] = "course-2026"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_no_password_set_means_no_password_form():
    at = start_app()
    assert len(at.tabs) == 3
    assert not [t for t in at.text_input if t.label == "Password"]


def test_password_set_hides_the_calculator():
    at = start_locked()
    assert len(at.tabs) == 0
    assert [t.label for t in at.text_input] == ["Password"]


def test_wrong_password_keeps_the_calculator_hidden():
    at = start_locked()
    at.text_input[0].set_value("guess")
    at.button[0].click().run()
    assert len(at.tabs) == 0
    assert [e.value for e in at.error] == ["That password is not right. Check it and try again."]


def test_right_password_opens_the_calculator():
    at = start_locked()
    at.text_input[0].set_value("course-2026")
    at.button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.tabs) == 3
    assert not [t for t in at.text_input if t.label == "Password"]


TTF_EXIT = "VIP TTF-THE-H DE>NL"


def test_tab3_gts_inputs_and_description(real_app):
    at = real_app
    at.selectbox(key="guar_tso").select("Gasunie Transport Services").run()
    assert at.selectbox(key="guar_point_GTS").options == [
        "VIP TTF-THE-H DE>NL (21Z0019743987060)", "VIP TTF-THE-H NL>DE (21Z0019743987060)"]
    assert "guar_stage" not in {r.key for r in at.radio}
    assert "guar_bundled" not in {c.key for c in at.checkbox}
    assert not {"guar_ceghix", "guar_ote", "guar_czk_rate"} & {t.key for t in at.text_input}
    expander = next(e for e in at.expander
                    if e.label == "How Gasunie Transport Services calculates the financial guarantee")
    text = " ".join(m.value for m in expander.markdown)
    for phrase in ("Annex 1", "3 × the maximum monthly invoice", "minus €20,000 per month", "reverse-charged",
                   "4 months after the contract expires"):
        assert phrase in text


def test_tab3_gts_rows_take_three_times_the_dearest_month(real_app):
    at = real_app
    add_booking(at, tso="Gasunie Transport Services", point_label=TTF_EXIT, q_year=2026, quarter=4)
    add_booking(at, tso="Gasunie Transport Services", point_label=TTF_EXIT, instrument="month", m_year=2027, month=1)
    at.selectbox(key="guar_gts_year").set_value(2026)
    at.selectbox(key="guar_gts_month").set_value(12).run()  # both rows are in gas year 2026/27
    table, total, _ = frames(at)[-3:]
    assert list(table.columns) == [
        "TSO", "Network point", "Product", "Capacity", "Surcharge (%)", "Currency",
        "Capacity fee", "Capacity fee guarantee", "VAT", "Total guarantee",
    ]
    assert table.values.tolist() == [
        ["Gasunie Transport Services", TTF_EXIT, "Quarter 2026 Q4", "100,000 kWh/h", "–", "EUR", "200,589.50",
         "202,769.82", "–", "202,769.82"],
        ["Gasunie Transport Services", TTF_EXIT, "Month 2027-01", "100,000 kWh/h", "–", "EUR", "119,567.43",
         "119,567.43", "–", "119,567.43"],
    ]
    assert total.values.tolist() == [["Total", "EUR", "320,156.93", "322,337.25", "0.00", "322,337.25"]]


def test_tab3_gts_total_counts_only_the_gas_year_as_of_a_month(real_app):
    at = real_app
    add_booking(at, tso="Gasunie Transport Services", point_label=TTF_EXIT, q_year=2026, quarter=4)
    add_booking(at, tso="Gasunie Transport Services", point_label=TTF_EXIT, instrument="gas_year", gas_year=2027)
    at.selectbox(key="guar_gts_year").set_value(2026)
    at.selectbox(key="guar_gts_month").set_value(12).run()
    table, total, exposure = frames(at)[-3:]
    gas_year_guarantee = table.values.tolist()[1][-1]  # the 2027/28 row keeps its own guarantee
    assert table.values.tolist()[0][-1] == "202,769.82"
    assert list(exposure.columns) == ["As of", "Gas year", "GTS rows counted", "Exposure"]
    assert exposure.values.tolist() == [["2026-12", "2026/27", 1, "202,769.82"]]
    assert total.values.tolist()[0][-3:] == ["202,769.82", "0.00", "202,769.82"]

    at.selectbox(key="guar_gts_year").set_value(2027)
    at.selectbox(key="guar_gts_month").set_value(10).run()
    _, total, exposure = frames(at)[-3:]
    assert exposure.values.tolist() == [["2027-10", "2027/28", 1, gas_year_guarantee]]
    assert total.values.tolist()[0][-1] == gas_year_guarantee
