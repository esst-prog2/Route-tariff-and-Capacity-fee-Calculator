## Context

Tab 3's rules live in `core/guarantee.py`; each maps tab 2's `FeeResult`, already raised by the surcharge, to a `GuaranteeResult` for one row. GASCADE bills in EUR per kWh/h. Unlike the other TSOs, GASCADE's deposit (GTC 36.6) is set on the shipper's whole portfolio over time: the higher of twice the average month of the past 12 months and the next two months.

## Goals / Non-Goals

**Goals:**
- Add GASCADE as a sixth TSO with no change to any other TSO's figure.
- One deposit for all GASCADE rows, as of a month the user picks.

**Non-Goals:**
- No rule for the first 6 months after admission (description only).
- No bookings outside the list (past GASCADE bookings count only if listed).
- No VAT, credit rating or advance payment input.

## Decisions

**1. A list-wide deposit, not a per-row one (the user's choice).** A first version read 36.6 per booking (the higher of 2 × the booking's average month and its first two months) and summed the rows. It counted the same months twice: a 200,000 kWh/h gas year 2026/27 plus a 450,000 kWh/h January 2027 gave 940,021.69 EUR, while 36.6 as of December 2026 gives 585,551.03. So `gascade_guarantee` returns the row's fee with no guarantee, and `gascade_deposit(fees, as_of)` works on all GASCADE rows.

**2. The month M and the two windows.** Monthly charges are the rows' invoice lines summed per calendar month (surcharge included). (a) averages the 12 months before M, or, when the first month with a charge before M is later, the months from it to M − 1 (the "shorter period of use"; empty months in between count), doubled and rounded to cents once; 0 with no month before M. (b) is months M + 1 and M + 2. M is chosen with a year and a month box under the list, starting on the current month. *Alternative:* the month before the first booked month. Rejected: the deposit is reviewed every six months (36.10), so the user needs to move M.

**3. Shown once, added to the EUR total.** GASCADE rows show "–" in the guarantee columns. A "GASCADE deposit" table under the totals shows M, (a) with its working, (b) and the deposit, and the deposit is added to the EUR total row's Capacity fee guarantee and Total guarantee (and so to the "All in EUR" row). The section appears only when the list has a GASCADE row.

**4. Real-file figures.** The scenarios use VIP Brandov-GASPOOL DE>CZ, the user's example: Gas year 2026/27 at 200,000 kWh/h and Month 2027-01 at 450,000 kWh/h, as of September 2026, December 2026 and June 2027.

## Risks / Trade-offs

- [Only listed bookings count] → The note and description say so; past bookings can be added to the list.
- [GASCADE asks for a deposit only in justified cases] → The description names the cases; the tab shows the amount if one is asked.
