## Why

The bank guarantees of the company's capacity bookings are monitored in a hand-made Excel file (for Eustream, "Bankgarancia igény számítás_éves aukció_EUSTREAM.xlsx": one row per booking with its capacity, surcharge, tariff, CEGHIX and two-month guarantees). Its formulas are typed by hand per row, so they drift from the TSOs' rules (a quarter's GfON always counts 62 days, a CEGHIX cell points at another row). Tab 3 of the app calculates the guarantees correctly, but it keeps no list between sessions and needs the app. The user wants tab 3 as an Excel file that holds all their bookings and, at the push of a button, records them with their guarantee amounts on a new sheet, like their monitoring file.

## What Changes

- New Excel workbook, the **Bank Guarantee Workbook**, `excel/bank_guarantee_calculator.xlsm`: a macro-enabled workbook (an exception to the "no macros" rule of the Capacity Fee Workbook), in English, for Microsoft 365 / Excel 2021.
  - A **Calculator** sheet with a list of 100 booking rows, each with tab 3's inputs as dropdowns or typed cells (TSO, network point, product, period, capacity, unit, stage, surcharge, CEGHIX, bundled, OTE index, CZK per EUR) and tab 3's results (direction, currency, tariff, the eight amount columns and a message).
  - The six tab 3 TSOs and their rules: Eustream, Gas Connect Austria, FGSZ, NET4GAS, Bulgartransgaz and GASCADE (with its list-wide deposit as of a chosen month).
  - Totals per currency, the totals in EUR from typed HUF and CZK rates, and the GASCADE deposit, above the list.
  - A **Save snapshot** button: one new sheet per TSO in the list, named "<TSO> <date>", holding that TSO's rows with live formulas, independent of the Calculator. A **Clear list** button.
  - A sheet with tab 3's description of each TSO's rule.
- New builder `build_guarantee_workbook.py` (logic in `core/guarantee_workbook.py`, VBA in `tools/excel/guarantee_macros.bas`, added by `tools/excel/add_macros.ps1` through Excel).
- New tests: structure tests that always run, and an Excel check (`pytest -m excel`) that compares every point, product and rule with `core/guarantee.py` and runs the snapshot macro.
- README section. The app and its specs do not change.

## Capabilities

### New Capabilities
- `excel-guarantee-workbook`: The Excel version of the Bank Guarantee Calculator with a booking list and snapshot sheets: what it offers and shows, how it follows the bank-guarantee-calculator rules, how it is built and checked against the app.

### Modified Capabilities
<!-- None: tab 3 and the Capacity Fee Workbook stay as they are. -->

## Impact

- **New code:** `core/guarantee_workbook.py`, `build_guarantee_workbook.py`, `tools/excel/guarantee_macros.bas`, `tools/excel/add_macros.ps1`; it reuses `core.tariffs`, `core.points`, `core.periods`, `core.money`, `core.fee` and the rule constants of `core.guarantee`, and `stretches` from `core.workbook`.
- **New files:** `excel/bank_guarantee_calculator.xlsm` (built and committed; it holds only the public tariffs), tests under `tests/`.
- **Dependencies:** none new. Building with macros needs Windows, Excel and "Trust access to the VBA project object model" during the build.
- **Upkeep:** a change to a tab 3 rule must also change the workbook and this spec; the Excel check catches a forgotten one.
