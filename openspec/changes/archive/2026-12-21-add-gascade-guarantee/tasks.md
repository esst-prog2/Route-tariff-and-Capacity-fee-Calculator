## 1. Core rule (`core/guarantee.py`)

- [x] 1.1 Add the `GASCADE` code to `core/points.py`, and `gascade_guarantee` (a row without a guarantee) registered after Bulgartransgaz
- [x] 1.2 Add `GascadeDeposit` and `gascade_deposit(fees, as_of)`; verify with hand-made months (no month before, the shorter period of use, empty months, the 12-month cap, half-up rounding once, the surcharge) and the real file (every GASCADE deposit scenario in the spec)
- [x] 1.3 Add `GASCADE_NOTE` to `GUARANTEE_NOTES` covering Section 36; verify with a test of its phrases

## 2. Tab 3 (`app.py`)

- [x] 2.1 Update the TSO dropdown test; add app tests for the GASCADE inputs and description, and its rows, columns and EUR total
- [x] 2.2 Show the "GASCADE deposit" section (the "Deposit as of" year and month boxes, its table and note) when the list has a GASCADE row, and add the deposit to the EUR total; add app tests for the section, the deposit as of December and September 2026, and its absence without a GASCADE row; verify that the full `pytest` passes

## 3. Wrap-up

- [x] 3.1 Name GASCADE on tab 3 in `README.md` and on the promo page, and log the implementation in `PLANNING_LOG.md`
- [x] 3.2 Start the app for the user to check (it started and answered on port 8501)
