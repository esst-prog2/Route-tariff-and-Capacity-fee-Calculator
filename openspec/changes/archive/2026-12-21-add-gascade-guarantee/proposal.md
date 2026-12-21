## Why

Tab 3 prices the guarantee for Eustream, Gas Connect Austria, FGSZ, NET4GAS and Bulgartransgaz, but routes from Germany to the Czech Republic and back cross GASCADE at VIP Brandov-GASPOOL. GASCADE's deposit rule is in Section 36 of its General Terms & Conditions for Entry/Exit Contracts (dated 31 July 2024, applicable from 1 October 2024).

## What Changes

- The TSO dropdown on tab 3 offers GASCADE after Bulgartransgaz, with its 2 single sides as on tab 2 (VIP Brandov-GASPOOL CZ>DE and DE>CZ). Like GCA, FGSZ, NET4GAS and Bulgartransgaz it hides the stage and CEGHIX and keeps the auction surcharge.
- GASCADE's deposit (36.6) is the higher of (a) twice the average monthly capacity charges of the past 12 months (or the shorter period of use) and (b) the charges of the two following months. It is set on the shipper's whole portfolio, so the tab works it out once for all GASCADE rows of the list, as of a "Deposit as of" month chosen under the list, and adds it to the EUR total. GASCADE rows show their capacity fee and "–" as their guarantee.
- No VAT (reverse charge for a Hungarian shipper), no commodity fee, no GfON.
- The rule for the first 6 months after admission is described in words only.
- A closed expander "How GASCADE calculates the financial guarantee" describes Section 36: when a deposit is asked, how much, new shippers, when, how long and the forms.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `bank-guarantee-calculator`: the TSO dropdown gains GASCADE; GASCADE's rows, its list-wide deposit and its description are added.

## Impact

- `core/points.py`: the `GASCADE` code.
- `core/guarantee.py`: `gascade_guarantee` (a row without a guarantee), `GascadeDeposit`, `gascade_deposit`, `GASCADE_NOTE` and `GASCADE_DEPOSIT_NOTE`, registered after Bulgartransgaz.
- `app.py` (tab 3): the "GASCADE deposit" section (the "Deposit as of" boxes and its table) and the deposit added to the EUR total.
- Tests: `tests/test_guarantee.py` and `tests/test_app.py`.
- `README.md` and the promo page (`docs/index.html`) name GASCADE on tab 3.
- No change to tabs 1 and 2, the tariff file or the Excel workbook.
