## 1. Rule

- [x] 1.1 Add the GTS code, `gts_guarantee` (dearest invoice line × min(3, months)), `GTS_NOTE` and the registry entries
- [x] 1.2 Unit tests on a hand-made table and the spec figures on the real tariff file

## 2. Tab 3

- [x] 2.1 App tests: the TSO list, GTS inputs and description, two rows and their total

## 3. Workbook

- [x] 3.1 Add `is_gts`, the formula branch, the `has_capg` flag and the short name "GTS"
- [x] 3.2 Run the Excel check (every GTS point and product against the app)
- [x] 3.3 Rebuild `excel/bank_guarantee_calculator.xlsm` with the macros and run the snapshot check

## 4. Docs

- [x] 4.1 README section and the promo page
- [x] 4.2 Planning log lines

## 5. One gas year in the total

- [x] 5.1 `gts_exposure` as of a month, with `GTS_EXPOSURE_NOTE`, and its unit tests
- [x] 5.2 The "GTS exposure" section on tab 3 and the EUR total, with app tests
- [x] 5.3 The GTS exposure block in the workbook and its Excel check
- [x] 5.4 Rebuild the `.xlsm` with the macros
