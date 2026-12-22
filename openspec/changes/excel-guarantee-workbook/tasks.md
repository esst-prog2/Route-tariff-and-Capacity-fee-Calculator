## 1. Workbook

- [x] 1.1 `core/guarantee_workbook.py`: data sheets (Lists, Points, MonthPrices, DayTariffs), the notes sheet and the Calculator with 100 booking rows, totals, rates and the GASCADE deposit
- [x] 1.2 Each TSO's rule in the row formulas, with tab 3's messages
- [x] 1.3 `tools/excel/guarantee_macros.bas` (Save snapshot, Clear list) and `tools/excel/add_macros.ps1`
- [x] 1.4 `build_guarantee_workbook.py`, with `--no-macros`
- [x] 1.5 Build and commit `excel/bank_guarantee_calculator.xlsm`

## 2. Checks

- [x] 2.1 Structure tests (`tests/test_guarantee_workbook.py`)
- [x] 2.2 Excel check against `core/guarantee.py` for every point, product, stage and surcharge, the messages, totals and GASCADE deposit (`tests/test_guarantee_workbook_excel.py`, `tests/guarantee_excel_check.ps1`)
- [x] 2.3 Excel check of the snapshot macro (`tests/guarantee_macro_check.ps1`)
- [ ] 2.4 The user enters their bookings in Excel, saves a snapshot and checks the figures by hand

## 3. Docs

- [x] 3.1 README section
