## MODIFIED Requirements

### Requirement: Booking inputs
The app SHALL have a third tab, "Bank Guarantee Calculator", after the Route Tariff Calculator and the Capacity Fee Calculator. The tab SHALL take:
- a TSO from a dropdown that offers Eustream, Gas Connect Austria, FGSZ, NET4GAS, Bulgartransgaz, GASCADE and then Gasunie Transport Services, starting on Eustream;
- a network point from a dropdown of that TSO's single sides, labelled as on tab 2;
- a product instrument (gas year, quarter, month or day) and its period, with the same pickers, choices and defaults as tab 2;
- a requested capacity with its unit (kWh/h, the default, or kWh/d), as on tab 2;
- for Eustream only, a stage: "Capacity auction" or "Booked capacity" (the default);
- an "Auction surcharge (%)" box, for every TSO and at either stage, that starts blank and carries the note "The auction surcharge (premium) in %, added to the tariff; leave it blank for none." A blank box means 0%; a decimal comma is accepted.

For Eustream at "Booked capacity" the tab SHALL also take the CEGHIX in EUR/MWh, in a box that starts blank and carries the note "Enter the CEGHIX valid on the day before the booking." For Eustream at "Capacity auction" the CEGHIX box SHALL NOT be shown. For Gas Connect Austria, FGSZ, NET4GAS, Bulgartransgaz, GASCADE and Gasunie Transport Services neither the stage nor the CEGHIX box SHALL be shown. FGSZ, NET4GAS, Bulgartransgaz, GASCADE and Gasunie Transport Services SHALL have no VAT input, and NET4GAS no credit limit input. For a NET4GAS exit point the tab SHALL also take, side by side, an "OTE index (EUR/MWh)" box with the note "The OTE index in EUR/MWh that NET4GAS uses for the variable part." and a "CZK per 1 EUR (variable part)" box with the note "The CZK per EUR rate that NET4GAS uses for the variable part.", both starting blank; a decimal comma is accepted as elsewhere ("24,36" is 24.36, but "107,705" is read as 107,705, so three decimals need a point). For a NET4GAS entry point neither box SHALL be shown. For a Bulgartransgaz point the tab SHALL also show a "Bundled capacity" checkbox, unticked at first, with the note "Bundled capacity (Regulation (EU) 2017/459): only half of the auction premium counts in the guarantee."; for every other TSO it SHALL NOT be shown.

#### Scenario: CEGHIX box only for booked capacity
- **WHEN** the TSO is Eustream and the stage is "Booked capacity"
- **THEN** the tab shows the CEGHIX box with the note "Enter the CEGHIX valid on the day before the booking."
- **WHEN** the stage is switched to "Capacity auction"
- **THEN** the CEGHIX box is not shown

#### Scenario: Surcharge box at both stages
- **WHEN** the tab opens, and again after the stage is switched to "Capacity auction"
- **THEN** the "Auction surcharge (%)" box is shown, blank

#### Scenario: Eustream and GCA are offered
- **WHEN** the user opens the TSO dropdown
- **THEN** the choices are Eustream, Gas Connect Austria, FGSZ, NET4GAS, Bulgartransgaz, GASCADE and Gasunie Transport Services, in that order, and Eustream is chosen

#### Scenario: Only Eustream is offered
- **WHEN** Eustream is the chosen TSO and the user opens the network point dropdown
- **THEN** it lists only Eustream's single sides (for example "Balassagyarmat SK>HU (21Z000000000358C)"), no GCA, FGSZ, NET4GAS, Bulgartransgaz, GASCADE or Gasunie Transport Services point

#### Scenario: GCA inputs
- **WHEN** the user chooses Gas Connect Austria
- **THEN** the network point dropdown lists GCA's single sides as on tab 2 (for example "Mosonmagyaróvár AT>HU (21Z000000000003C)"), the "Auction surcharge (%)" box is shown, and neither the stage nor the CEGHIX box is shown

#### Scenario: FGSZ inputs
- **WHEN** the user chooses FGSZ
- **THEN** the network point dropdown lists FGSZ's 14 single sides as on tab 2 (for example "Csanádpalota HU>RO (21Z000000000236Q)" and "Mosonmagyaróvár AT>HU (21Z000000000003C)"), the "Auction surcharge (%)" box is shown, and no stage, CEGHIX or VAT input is shown

#### Scenario: NET4GAS inputs
- **WHEN** the user chooses NET4GAS
- **THEN** the network point dropdown lists NET4GAS's 6 single sides as on tab 2 (for example "Lanžhot CZ>SK (21Z000000000061Z)"), the "Auction surcharge (%)" box is shown, and no stage, CEGHIX, VAT or credit limit input is shown
- **WHEN** the point is Lanžhot CZ>SK
- **THEN** the blank OTE index and CZK per 1 EUR (variable part) boxes are shown
- **WHEN** the point is Lanžhot SK>CZ
- **THEN** neither box is shown

#### Scenario: Bulgartransgaz inputs
- **WHEN** the user chooses Bulgartransgaz
- **THEN** the network point dropdown lists Bulgartransgaz's 13 single sides as on tab 2 (for example "Kulata/Sidirokastron BG>GR (21Z000000000020C)"), the "Auction surcharge (%)" box and the unticked "Bundled capacity" checkbox with its note are shown, and no stage, CEGHIX, VAT, OTE index or rate input is shown
- **WHEN** the user then chooses FGSZ
- **THEN** the "Bundled capacity" checkbox is not shown

#### Scenario: GASCADE inputs
- **WHEN** the user chooses GASCADE
- **THEN** the network point dropdown lists GASCADE's 2 single sides as on tab 2, "VIP Brandov-GASPOOL CZ>DE (21Z0000000004863)" and "VIP Brandov-GASPOOL DE>CZ (21Z0000000004863)", the "Auction surcharge (%)" box is shown, and no stage, CEGHIX, VAT, OTE index, rate or bundled input is shown

#### Scenario: Gasunie Transport Services inputs
- **WHEN** the user chooses Gasunie Transport Services
- **THEN** the network point dropdown lists its 2 single sides as on tab 2, "VIP TTF-THE-H DE>NL (21Z0019743987060)" and "VIP TTF-THE-H NL>DE (21Z0019743987060)", the surcharge box is shown, and no stage, CEGHIX, OTE index, CZK rate or bundled input is shown

### Requirement: Table columns and total
Each row SHALL show these columns, in this order:
- TSO;
- Network point, as name and flow, e.g. "Balassagyarmat SK>HU";
- Product: the instrument and period, e.g. "Quarter 2026 Q4", "Gas year 2025/26", "Month 2027-01", "Day 2026-12-05";
- Capacity, as typed with its unit, with thousands separators, e.g. "100,000 kWh/h";
- Stage;
- Surcharge (%), as typed, e.g. "10" or "2.5", or "–" when there is none (blank or 0);
- Bundled: "Yes" or "No" for a Bulgartransgaz row, "–" for any other;
- CEGHIX (EUR/MWh);
- OTE index (EUR/MWh), as typed;
- CZK per EUR, as typed;
- Currency: EUR for Eustream, Gas Connect Austria, Bulgartransgaz, GASCADE and Gasunie Transport Services, HUF for FGSZ, CZK for NET4GAS;
- Capacity fee;
- GfON fee;
- Commodity / volume fee;
- Capacity fee guarantee;
- GfON fee guarantee;
- Commodity / volume fee guarantee;
- VAT;
- Total guarantee.

The Stage, CEGHIX (EUR/MWh), GfON fee and GfON fee guarantee columns SHALL be shown only when the list holds at least one Eustream row; otherwise they SHALL be left out of both the list and the total table, and the other columns keep their order.

Every amount SHALL be in the row's currency with thousands separators: EUR and CZK with two decimals, HUF in whole forints. For an Eustream row, the Commodity / volume fee, Commodity / volume fee guarantee and VAT cells SHALL show "–". For an Eustream "Capacity auction" row, the CEGHIX, GfON fee and GfON fee guarantee cells SHALL also show "–", and the total guarantee SHALL equal the capacity fee guarantee. For a Gas Connect Austria row, the Stage, CEGHIX, GfON fee, GfON fee guarantee and VAT cells SHALL show "–", and the total guarantee SHALL equal the capacity fee guarantee plus the commodity / volume fee guarantee; for a GCA day row the capacity fee guarantee, commodity / volume fee guarantee and total guarantee cells SHALL also show "–". For an FGSZ row, the Stage, CEGHIX, GfON fee and GfON fee guarantee cells SHALL show "–", and the total guarantee SHALL equal the capacity fee guarantee plus the commodity / volume fee guarantee plus the VAT. For a NET4GAS row, the Stage, CEGHIX, GfON fee, GfON fee guarantee, Commodity / volume fee guarantee and VAT cells SHALL show "–", the Commodity / volume fee cell SHALL show the variable part (0.00 at an entry point), and the total guarantee SHALL equal the capacity fee guarantee. For every row other than a NET4GAS exit row, the OTE index and CZK per EUR cells SHALL show "–". For a Bulgartransgaz row, the Stage, CEGHIX, GfON fee, GfON fee guarantee, Commodity / volume fee and Commodity / volume fee guarantee cells SHALL show "–", and the total guarantee SHALL equal the capacity fee guarantee plus the VAT. For a GASCADE row, the Stage, CEGHIX, GfON fee, GfON fee guarantee, Commodity / volume fee, Commodity / volume fee guarantee, Capacity fee guarantee, VAT and Total guarantee cells SHALL show "–": GASCADE's deposit is one amount for all GASCADE rows (see GASCADE deposit), added to the EUR total row's Capacity fee guarantee and Total guarantee.

The OTE index (EUR/MWh) and CZK per EUR columns SHALL be shown only when the list holds at least one NET4GAS exit row; otherwise they SHALL be left out of the list, and the other columns keep their order. The Bundled column SHALL be shown only when the list holds at least one Bulgartransgaz row; otherwise it SHALL be left out of the list. The Commodity / volume fee and Commodity / volume fee guarantee columns SHALL be shown only when at least one row of the list has a commodity / volume fee (a Gas Connect Austria, FGSZ or NET4GAS row); otherwise, as for a list of only Eustream, Bulgartransgaz and GASCADE rows, they SHALL be left out of both the list and the total table, and the other columns keep their order.

A total table under the list SHALL have one row per currency present in the list, EUR first, then HUF, then CZK, labelled "Total" with that currency in its Currency column; each SHALL add up every amount column of the list's rows in that currency, counting "–" as zero.

For each currency other than EUR present in the list (HUF, CZK), the tab SHALL show under the total table a "<currency> per 1 EUR" box ("HUF per 1 EUR", "CZK per 1 EUR") that starts blank. When every such box holds a positive number (a decimal comma is accepted), the total table SHALL end with a row "All in EUR (1 EUR = <rate> <currency> = <rate> <currency>)", naming each rate in the order of the total rows (e.g. "All in EUR (1 EUR = 400 HUF)" or "All in EUR (1 EUR = 400 HUF = 25 CZK)"), with EUR as its currency, in which each amount column is the EUR total plus each other currency's total divided by its rate, rounded to cents once. While any of these boxes is blank the row SHALL NOT be shown; when one holds anything else the tab SHALL show "The <currency> per EUR rate must be a positive number." (e.g. "The HUF per EUR rate must be a positive number.") and SHALL NOT show the row.

When the list holds at least one Gas Connect Austria day row, the tab SHALL show under the table the note "Gas Connect Austria asks no security deposit for day contracts: they are covered by its one-off activation deposit of EUR 100,000, which is not included in the total."

#### Scenario: Total of a mixed list
- **WHEN** the list holds the Balassagyarmat SK>HU rows of the scenarios below: 2026 Q4 booked (total guarantee 280,104.80), January 2027 booked (140,060.40) and 5 December 2026 at auction (7,896.00)
- **THEN** the total row's total guarantee is 428,061.20 EUR

#### Scenario: Total of a list with both TSOs
- **WHEN** the list holds Balassagyarmat SK>HU, Quarter 2026 Q4, 100,000 kWh/h, booked, CEGHIX 30 (Eustream, total guarantee 280,104.80), Mosonmagyaróvár AT>HU, Quarter 2026 Q4, 120,000 kWh/h (GCA, 121,080.60) and Mosonmagyaróvár AT>HU, Day 2026-12-05, 120,000 kWh/h (GCA, "–")
- **THEN** the EUR total row shows a capacity fee of 514,056.00, a GfON fee of 58,180.80, a commodity / volume fee of 32,041.69, a capacity fee guarantee of 340,960.00, a GfON fee guarantee of 39,208.80, a commodity / volume fee guarantee of 21,016.60 and a total guarantee of 401,185.40 EUR, there is no HUF or CZK total row and no rate box, and the activation deposit note is shown under the table

#### Scenario: No day note without a GCA day row
- **WHEN** the list holds only GCA quarter rows and Eustream day rows
- **THEN** the activation deposit note is not shown

#### Scenario: EUR and HUF totals and the combined EUR total
- **WHEN** the list holds Balassagyarmat SK>HU, Quarter 2026 Q4, 100,000 kWh/h, booked, CEGHIX 30 (Eustream, 280,104.80 EUR) and Csanádpalota HU>RO, Quarter 2026 Q4, 100,000 kWh/h (FGSZ, 22,729,581 HUF)
- **THEN** the total table has a "Total" EUR row with a total guarantee of 280,104.80 and a "Total" HUF row with a total guarantee of 22,729,581, and a blank "HUF per 1 EUR" box is shown
- **WHEN** the box is set to "400"
- **THEN** a last row "All in EUR (1 EUR = 400 HUF)" shows a total guarantee of 336,928.75 EUR (280,104.80 + 22,729,581 / 400 = 56,823.95)
- **WHEN** the box is set to "abc"
- **THEN** the tab shows "The HUF per EUR rate must be a positive number." and the combined row is not shown

#### Scenario: No Eustream row, no Stage, CEGHIX or GfON columns
- **WHEN** the list holds only Gas Connect Austria and FGSZ rows
- **THEN** neither the list nor the total table has a Stage, CEGHIX (EUR/MWh), GfON fee or GfON fee guarantee column, and the list's columns are TSO, Network point, Product, Capacity, Surcharge (%), Currency, Capacity fee, Commodity / volume fee, Capacity fee guarantee, Commodity / volume fee guarantee, VAT, Total guarantee
- **WHEN** an Eustream booking is added to the same list
- **THEN** the four columns appear again, with "–" in the GCA and FGSZ rows

#### Scenario: EUR, HUF and CZK totals and the combined EUR total
- **WHEN** the list holds Balassagyarmat SK>HU, Quarter 2026 Q4, 100,000 kWh/h, booked, CEGHIX 30 (Eustream, 280,104.80 EUR), Csanádpalota HU>RO, Quarter 2026 Q4, 100,000 kWh/h (FGSZ, 22,729,581 HUF) and Lanžhot CZ>SK, Quarter 2026 Q4, 100,000 kWh/h (NET4GAS, 798,512.00 CZK)
- **THEN** the total table has "Total" rows for EUR, HUF and CZK, in that order, the CZK row with a total guarantee of 798,512.00, and blank "HUF per 1 EUR" and "CZK per 1 EUR" boxes are shown
- **WHEN** only the HUF box is set to "400"
- **THEN** the combined row is not shown
- **WHEN** the CZK box is also set to "25"
- **THEN** a last row "All in EUR (1 EUR = 400 HUF = 25 CZK)" shows a total guarantee of 368,869.23 EUR (280,104.80 + 22,729,581 / 400 + 798,512.00 / 25)
- **WHEN** the CZK box is set to "abc"
- **THEN** the tab shows "The CZK per EUR rate must be a positive number." and the combined row is not shown

#### Scenario: Bulgartransgaz rows and the Bundled column
- **WHEN** the list holds Kulata/Sidirokastron BG>GR, Quarter 2026 Q4, 100,000 kWh/h, surcharge 10, bundled (total guarantee 58,041.83) and the same booking without surcharge, not bundled (55,277.93)
- **THEN** the list's columns are TSO, Network point, Product, Capacity, Surcharge (%), Bundled, Currency, Capacity fee, Capacity fee guarantee, VAT, Total guarantee (no commodity / volume columns, since no row has a commodity fee); the Bundled cells read "Yes" and "No"; and the EUR total guarantee is 113,319.76
- **WHEN** an FGSZ booking is added
- **THEN** its Bundled cell shows "–", and the Commodity / volume fee columns appear, with "–" in the Bulgartransgaz rows

#### Scenario: An Eustream-only list has no commodity columns
- **WHEN** the list holds only Eustream rows
- **THEN** neither the list nor the total table has a Commodity / volume fee or Commodity / volume fee guarantee column

#### Scenario: GASCADE rows and their total
- **WHEN** the list holds VIP Brandov-GASPOOL DE>CZ, Gas year 2026/27, 200,000 kWh/h and Month 2027-01, 450,000 kWh/h, and the deposit is as of December 2026
- **THEN** the list's columns are TSO, Network point, Product, Capacity, Surcharge (%), Currency, Capacity fee, Capacity fee guarantee, VAT, Total guarantee; the rows show capacity fees of 1,449,397.26 and 349,227.74 EUR and "–" in the guarantee and VAT columns; and the EUR total row shows a capacity fee of 1,798,625.00 and a capacity fee guarantee and total guarantee of 585,551.03, the GASCADE deposit

## ADDED Requirements

### Requirement: Gasunie Transport Services exposure
For Gasunie Transport Services (GTS), a row's capacity fee SHALL be the total that tab 2 shows for the same point, instrument, period, capacity and unit, in EUR, raised by the row's auction surcharge and rounded to cents once, as for the other TSOs. The guarantee SHALL be the exposure from contracting capacity under Annex 1, B1.5, of GTS's Transmission Code Gas TSO (valid from 3 June 2020), for a recognised programme-responsible party: the largest line of the row's monthly invoice (as tab 2 shows it, raised by the surcharge) times the number of invoice lines, at most 3. So a gas year and a quarter take 3 × their most expensive month, and a month and a day their whole fee. The end user's variant (minus €20,000 per month), the balancing exposure, the credit limit and the €100,000 imbalance reservation SHALL NOT be included. No VAT SHALL be added (reverse charge for a Hungarian shipper). The row SHALL show the capacity fee, the capacity fee guarantee and a total guarantee equal to it, and "–" for the GfON, commodity / volume and VAT columns.

#### Scenario: Quarter
- **WHEN** the booking is VIP TTF-THE-H DE>NL, Quarter 2026 Q4, 100,000 kWh/h
- **THEN** the currency is EUR, the capacity fee 200,589.50 and the capacity fee guarantee and total guarantee 202,769.82 (3 × October's 67,589.94)

#### Scenario: Gas year across a tariff change
- **WHEN** the booking is VIP TTF-THE-H DE>NL, Gas year 2026/27, 100,000 kWh/h
- **THEN** the capacity fee is 554,538.92 and the guarantee 146,801.70, 3 × the dearest month

#### Scenario: Month and day
- **WHEN** the booking is VIP TTF-THE-H DE>NL, Month 2027-01, 100,000 kWh/h, and then Day 2026-12-05
- **THEN** the guarantee equals the capacity fee: 119,567.43, and 4,066.25

The rows of different gas years SHALL NOT be added up. When the list holds at least one GTS row, the tab SHALL show under the total table a "GTS exposure" section with two boxes, "Exposure as of: year" (last year to two years ahead, starting on the current year) and "Exposure as of: month" (January to December, starting on the current month), and a table with one row: As of (YYYY-MM), Gas year (e.g. "2026/27"), GTS rows counted, and Exposure, the sum of the guarantees of the GTS rows whose period starts in the gas year (1 October to 30 September) holding that month, in EUR. The note "The GTS rows of the chosen month's gas year (1 October to 30 September), each with its own guarantee, in EUR; this amount, not every GTS row, goes into the EUR total's capacity fee guarantee and total guarantee. Only the listed bookings count." SHALL follow. The EUR total's capacity fee guarantee and total guarantee SHALL count that exposure instead of the GTS rows' own guarantees; every GTS row SHALL still show its own guarantee, and its capacity fee SHALL count in the total as usual. With no GTS row the section SHALL NOT be shown.

#### Scenario: Two rows and their total
- **WHEN** the list has VIP TTF-THE-H DE>NL, Quarter 2026 Q4 and Month 2027-01, both 100,000 kWh/h, and the exposure is as of December 2026
- **THEN** the EUR total row shows a capacity fee of 320,156.93 and a capacity fee guarantee and total guarantee of 322,337.25, both rows being in gas year 2026/27

#### Scenario: Only the as-of gas year counts
- **WHEN** the list has VIP TTF-THE-H DE>NL, Quarter 2026 Q4 and Gas year 2027/28, both 100,000 kWh/h, and the exposure is as of December 2026
- **THEN** the GTS exposure table shows "2026-12", "2026/27", 1 row and 202,769.82, and the EUR total's guarantees are 202,769.82
- **WHEN** the exposure is set to October 2027
- **THEN** it shows "2027/28", 1 row and the gas year row's own guarantee, which is also the EUR total's total guarantee

### Requirement: Description of Gasunie Transport Services' rule
When Gasunie Transport Services is the chosen TSO, the tab SHALL show, under the TSO dropdown, a closed expander "How Gasunie Transport Services calculates the financial guarantee". The description SHALL be taken from Annex 1 (Creditworthiness requirements) of GTS's Transmission Code Gas TSO valid from 3 June 2020, say that only ACM's Dutch decisions are binding, and cover:
- how much (B1.5): the exposure compared with the credit limit; 3 × the maximum monthly invoice for a contract of more than three months, less in proportion for a shorter one, which the tab works out per booking, counting in the total only the bookings of the gas year chosen in "Exposure as of"; the end user's variant minus €20,000 per month; that B1.5 counts VAT but the tab adds none (reverse charge); the balancing exposure and overdue invoices, not included;
- the risk categories and credit limit (B1.1–B1.3, B1.6): low, medium or high from the Moody's and S&P ratings or the annual accounts; 6% or 3% of equity minus intangible fixed assets, adjusted by 10% and 5%; the €100,000 imbalance reservation; a high-risk party's credit limit equals its security; not subtracted by the tab;
- when (B1.4, B1.8, B1.10): security for high-risk parties, more to raise a credit limit, additional security as soon as the exposure exceeds the credit limit, and what GTS may do then;
- how long (B1.4): at least 4 months after the contract expires;
- the forms (B1.4): published on GTS's website.

#### Scenario: Gasunie Transport Services description
- **WHEN** Gasunie Transport Services is the chosen TSO
- **THEN** the tab shows a closed expander "How Gasunie Transport Services calculates the financial guarantee" that mentions Annex 1, 3 × the maximum monthly invoice, minus €20,000 per month, the reverse charge and 4 months after the contract expires
