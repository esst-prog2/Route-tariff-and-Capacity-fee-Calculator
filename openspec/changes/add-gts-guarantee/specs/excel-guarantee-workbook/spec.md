## MODIFIED Requirements

### Requirement: Booking list
The Calculator sheet SHALL hold a list of 100 booking rows. Each row SHALL take tab 3's inputs (see bank-guarantee-calculator) in its own columns: a TSO dropdown with the seven tab 3 TSOs (Eustream, Gas Connect Austria, FGSZ, NET4GAS, Bulgartransgaz, GASCADE, Gasunie Transport Services); a network point dropdown that follows the TSO and uses tab 3's labels; a product dropdown (Gas year, Quarter, Month, Day); a period dropdown that follows the product ("2026/27", "2026 Q4", "2026-10", from the earliest tariff of the seven TSOs to three gas years after the build), where a Day is typed as YYYY-MM-DD; the capacity; a unit dropdown (kWh/h, kWh/d; blank means kWh/h); a stage dropdown (Eustream only); the auction surcharge in %; the CEGHIX (Eustream, booked capacity); Bundled Yes or No (Bulgartransgaz); the OTE index and the CZK per EUR rate (NET4GAS exit points). Inputs a row's TSO does not use SHALL be greyed out.

#### Scenario: A row of the monitoring file
- **WHEN** a row has Eustream, Balassagyarmat HU>SK, Gas year 2026/27, 618,000 kWh/h, Booked capacity, CEGHIX 45.902
- **THEN** it shows Entry, EUR, capacity fee guarantee 992,508.00, GfON fee guarantee 366,607.79 and total guarantee 1,359,115.79

#### Scenario: An empty row
- **WHEN** every input cell of a row is blank
- **THEN** its result cells and message are blank and it counts in no total

#### Scenario: A Gasunie Transport Services row
- **WHEN** a row has Gasunie Transport Services, VIP TTF-THE-H DE>NL, Quarter 2026 Q4, 100,000 kWh/h
- **THEN** it shows Exit, EUR, capacity fee 200,589.50, capacity fee guarantee and total guarantee 202,769.82, and "–" in the GfON, commodity / volume and VAT columns

### Requirement: Snapshot sheets
A "Save snapshot" button on the Calculator SHALL add, for each TSO with a row in the list, a new sheet named "<TSO short name> <YYYY-MM-DD>" (Eustream, GCA, FGSZ, NET4GAS, Bulgartransgaz, GASCADE, GTS) (with " (2)", " (3)", ... when the name exists), holding only that TSO's rows, its totals and (for GASCADE) its deposit or (for GTS) its exposure, without buttons. A snapshot SHALL keep calculating on its own: a change in it updates its own amounts and totals and nothing else, and a later change on the Calculator does not change it. A "Clear list" button SHALL empty the Calculator's booking inputs after a confirmation.

#### Scenario: Two TSOs in the list
- **WHEN** the list has two Eustream rows and one FGSZ row and the user clicks Save snapshot on 22 December 2026
- **THEN** sheets "Eustream 2026-12-22" (the two Eustream rows) and "FGSZ 2026-12-22" (the FGSZ row) appear, with the same figures as the Calculator

#### Scenario: Editing a snapshot
- **WHEN** the user changes a capacity on a snapshot sheet
- **THEN** that row's guarantees and the snapshot's totals follow, while the Calculator stays as it was

### Requirement: Built from the tariff file and checked against the app
`build_guarantee_workbook.py` SHALL build the workbook from a tariff file (by default `data/real/tariffs_real.xlsx`) with the app's loader, catalog and rules, writing nothing when the app rejects the file; `--no-macros` SHALL write the same formulas as a plain `.xlsx`. An Excel check, run with `pytest -m excel` where Excel is installed, SHALL recalculate the workbook and compare every network point of the seven TSOs with every product, stage and surcharge, the messages, the totals and the GASCADE deposit with `core.guarantee`, and run the snapshot macro.

#### Scenario: A rule changes on tab 3
- **WHEN** a guarantee rule in `core/guarantee.py` changes and the workbook builder does not
- **THEN** the Excel check fails

### Requirement: Totals and GASCADE deposit
Above the list, the sheet SHALL show one total row per currency present (EUR, HUF, CZK) for each amount column, and an "All in EUR" row once a rate is typed for every non-EUR currency present (each column exact, rounded to cents once), with a message naming a missing rate. When the list has a priced GASCADE row, it SHALL show GASCADE's deposit for all GASCADE rows together as tab 3 does, as of a year and month that start on the current month and can be typed: (a), (b) and the higher of them, added to the EUR total's Capacity fee guarantee and Total guarantee. When the list has a priced Gasunie Transport Services row, it SHALL show, beside the GASCADE deposit, the GTS exposure as tab 3 does, as of its own year and month that start on the current month and can be typed: the gas year, the GTS rows counted and the exposure, the sum of the guarantees of the GTS rows of that gas year. The EUR total's Capacity fee guarantee and Total guarantee SHALL count that exposure instead of every GTS row's guarantee.

#### Scenario: GASCADE example
- **WHEN** the list has VIP Brandov-GASPOOL DE>CZ gas year 2026/27 at 200,000 kWh/h and January 2027 at 450,000 kWh/h, as of December 2026
- **THEN** the deposit is 585,551.03 EUR

#### Scenario: GTS rows of two gas years
- **WHEN** the list has GTS rows of gas years 2026/27 and 2027/28 and the GTS exposure is as of December 2026, then October 2027
- **THEN** the exposure and the EUR total's guarantees count first only the 2026/27 rows, then only the 2027/28 rows, as tab 3 does
