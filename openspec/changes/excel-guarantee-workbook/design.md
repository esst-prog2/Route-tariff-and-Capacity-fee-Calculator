## Context

Tab 3 (`core/guarantee.py`) prices one booking at a time and keeps the list in the browser session. The Capacity Fee Workbook (`core/workbook.py`) already shows how to put tab 2 into formulas: data resolved in Python, written to hidden sheets, Excel only looking up and splitting. The user's monitoring file has one sheet per TSO with one row per booking.

## Goals / Non-Goals

**Goals:** the same figures as tab 3 for every booking; many bookings at once; a button that records the list on a new sheet that keeps calculating; built from the tariff file and checked against the app in real Excel.

**Non-Goals:** the booking platform (RBP / PRISMA) and the guarantee lodged with it, which the user decided not to track; the per-point period lists of the app (one list per product is used); any change to the app.

## Decisions

1. **Macro-enabled `.xlsm`.** A button that adds sheets needs VBA. The user accepted the exception to the no-macros rule for this workbook only.
2. **Each row calculates in its own hidden columns.** A snapshot is a copy of the Calculator sheet. If rows read a shared calculation sheet, every copy would follow the Calculator. So every step of a booking (about 430 cells: scalars, then twelve month slots per quantity) sits in hidden columns AA onwards of its own row, reading only its own row and the shared read-only data sheets. Totals and the GASCADE deposit sit above the list, so deleting rows in a snapshot leaves them in place and their ranges shrink with the list.
3. **Monthly prices are prepared in Python.** For each point of the six TSOs, `MonthPrices` holds, per month, the gas year, quarter and month price cells as `fee.calculate_fee` uses them (the row valid on each day, rounded as the TSO bills it, day-weighted over the month), the covered days and the first day without a tariff. A booking then needs only one lookup per month. A Day reads `DayTariffs` (each stretch's day prices) with SUMIFS. This keeps the formulas short and the floating point close to the exact fractions.
4. **The invoice is split as in Python.** The capacity fee is rounded once, then split over the months by largest remainder (ties to the earlier month), using the month prices (equal months) or price × days as weights; the surcharge total is split again in proportion to those amounts, as `with_surcharge`. The rule columns then follow `core/guarantee.py` one to one, with "–" where the app's field is None.
5. **Snapshot per TSO.** "Save snapshot" makes one sheet per TSO present ("Eustream 2026-12-22", " (2)" when taken twice a day), deletes the other rows and the buttons, and keeps the sheet protected without a password. Its logic is a function `MakeSnapshots` so the Excel check can run it without a message box.
6. **Macros added by Excel.** openpyxl cannot write VBA, so the builder saves the `.xlsx`, then `add_macros.ps1` imports the module, adds the two buttons and saves as `.xlsm`. This needs "Trust access to the VBA project object model" during the build; on the user's machine it is turned on only for the build and removed afterwards. `--no-macros` writes the formulas alone.
7. **Period lists** run from the earliest tariff of the six TSOs (gas year 2020/21) to three gas years after the build; quarters and months to the end of the following calendar year. The Period column is text, so "2026-10" is never turned into a date; a Day is typed as YYYY-MM-DD.

## Risks / Trade-offs

- [The lists stop three gas years after the build] → rebuild at least yearly (README).
- [Floating point in Excel vs fractions in Python] → amounts are pre-rounded to 6 decimals before rounding to cents, as in the Capacity Fee Workbook; the Excel check compares 424 bookings plus messages, totals and deposits.
- [Macros may be blocked by company policy] → everything but the two buttons works without them; the README says so.
