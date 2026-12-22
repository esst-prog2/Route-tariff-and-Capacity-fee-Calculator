## Why

The user added Gasunie Transport Services' (GTS) Transmission Code Gas TSO and wants GTS's financial security on tab 3 and in the Bank Guarantee Workbook, like the six TSOs already there.

## What Changes

- Tab 3 offers Gasunie Transport Services as the seventh TSO, with its two points (VIP TTF-THE-H DE>NL and NL>DE).
- A GTS row's guarantee is the capacity exposure of Annex 1, B1.5, for a recognised programme-responsible party: the dearest month of the row's invoice times its months, at most 3 (a gas year or quarter 3 × its dearest month, a month or day its whole fee). There is no VAT, because the reverse charge applies.
- The GTS rows of different gas years are not added up. A "GTS exposure" section with "as of" year and month boxes counts only the rows of that month's gas year in the EUR total. The rows still show their own guarantee.
- A closed expander describes GTS's rule from Annex 1 (B1.1–B1.10).
- The workbook gets the same rule in its formulas and "GTS" as its snapshot short name. The Excel check covers GTS's points.
- README and the promo page list the seventh TSO.

## Capabilities

### New Capabilities

### Modified Capabilities
- `bank-guarantee-calculator`: the TSO list, GTS's inputs and currency, the GTS exposure, and its description.
- `excel-guarantee-workbook`: the seventh TSO in the list, the snapshot name and the Excel check.

## Impact

- `core/points.py` (GTS code), `core/guarantee.py` (rule, note, registries) and `core/guarantee_workbook.py` (formula, short name).
- `tests/test_guarantee.py`, `tests/test_app.py` and `tests/test_guarantee_workbook.py`.
- README, `docs/index.html`, and the rebuilt `excel/bank_guarantee_calculator.xlsm`.
