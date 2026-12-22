"""Bank Guarantee Calculator: the financial guarantee a TSO requires for one
capacity booking, at a capacity auction or for booked capacity.

Each TSO has its own rule in `GUARANTEE_RULES`; the public entry point is
`calculate_guarantee`, which returns a `GuaranteeResult` or a `FeeError`
carrying a message for the user. Amounts are exact until they are rounded
to cents, as on tab 2."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from typing import Callable

from .fee import DAY, GAS_YEAR, MONTH, QUARTER, FeeError, FeeResult, calculate_fee
from .money import (CZK, minor_to_major, parse_fx_rate, parse_number, rate_message, round_minor,
                    split_by_weights)
from . import periods
from .points import BULGARTRANSGAZ, ENTRY, EUSTREAM, EXIT, FGSZ, GASCADE, GCA, GTS, NET4GAS, Point
from .tariffs import TariffTable

AUCTION = "Capacity auction"  # the guarantee covers the capacity fee only
BOOKED = "Booked capacity"  # it also covers the GfON
STAGES = (AUCTION, BOOKED)

CEGHIX_MESSAGE = "CEGHIX must be a positive number."
CEGHIX_NOTE = "Enter the CEGHIX valid on the day before the booking."
SURCHARGE_MESSAGE = "The surcharge must be a percentage of 0 or more."
SURCHARGE_NOTE = "The auction surcharge (premium) in %, added to the tariff; leave it blank for none."
OTE_MESSAGE = "The OTE index must be a positive number."
OTE_NOTE = "The OTE index in EUR/MWh that NET4GAS uses for the variable part."
CZK_RATE_MESSAGE = rate_message(CZK)
CZK_RATE_NOTE = "The CZK per EUR rate that NET4GAS uses for the variable part."

# Products longer than two months, whose guarantee is two months' payment instead of the total.
TWO_MONTH_INSTRUMENTS = (GAS_YEAR, QUARTER)


@dataclass(frozen=True)
class GuaranteeResult:
    """Amounts in cents of `currency`; the GfON fields are None at a capacity auction and for a
    TSO without a GfON, the capacity fee guarantee is None when the TSO asks for none (a GCA day)."""

    fee: FeeResult
    capacity_fee: int
    capacity_fee_guarantee: int | None
    gfon_fee: int | None = None
    gfon_fee_guarantee: int | None = None
    surcharge: Fraction = Fraction(0)  # the auction surcharge in %, already included in `fee` and the amounts
    commodity_fee: int | None = None  # GCA's commodity charge or FGSZ's volume fee; None for a TSO without one
    commodity_fee_guarantee: int | None = None
    vat: int | None = None  # FGSZ's VAT on its guarantee; None for a TSO whose guarantee has none

    @property
    def currency(self) -> str:
        return self.fee.currency

    @property
    def total_guarantee(self) -> int | None:
        """The sum of the guarantees and the VAT, None counting as 0; None when no guarantee is required."""
        parts = (self.capacity_fee_guarantee, self.gfon_fee_guarantee, self.commodity_fee_guarantee, self.vat)
        if all(part is None for part in parts):
            return None
        return sum(part or 0 for part in parts)


def parse_ceghix(text) -> Fraction | FeeError:
    """A typed CEGHIX in EUR/MWh: a positive number, else the CEGHIX message."""
    try:
        ceghix = parse_number(text)
    except ValueError:
        return FeeError(CEGHIX_MESSAGE)
    return ceghix if ceghix > 0 else FeeError(CEGHIX_MESSAGE)


def parse_surcharge(text) -> Fraction | FeeError:
    """A typed auction surcharge in %: blank means 0, else a number of 0 or more."""
    if text is None or str(text).strip() == "":
        return Fraction(0)
    try:
        surcharge = parse_number(text)
    except ValueError:
        return FeeError(SURCHARGE_MESSAGE)
    return surcharge if surcharge >= 0 else FeeError(SURCHARGE_MESSAGE)


def with_surcharge(result: FeeResult, surcharge: Fraction) -> FeeResult:
    """The fee with the auction surcharge: capacity x tariff + capacity x tariff x surcharge / 100, rounded
    to cents once; the invoice is split in the same proportions as without it, so it adds up to the total."""
    if surcharge == 0:
        return result
    exact_total = result.exact_total * (1 + surcharge / 100)
    total = round_minor(exact_total, result.currency)
    weights = [line.amount for line in result.invoice]
    if not any(weights):
        weights = [line.days for line in result.invoice]
    amounts = split_by_weights(total, weights)
    invoice = tuple(replace(line, amount=a) for line, a in zip(result.invoice, amounts))
    return replace(result, exact_total=exact_total, total=total, invoice=invoice)


def gfon_rate(ceghix: Fraction) -> Fraction:
    """Eustream's neutrality fee (GfON) in EUR/MWh: (CEGHIX + 1) x 0.85 / 100, not rounded."""
    return (ceghix + 1) * Fraction(85, 100) / 100


def _two_largest(amounts) -> Fraction | int:
    return sum(sorted(amounts, reverse=True)[:2])


def eustream_guarantee(result: FeeResult, ceghix: Fraction | None) -> GuaranteeResult:
    """Operational Order 7.6.2: for a gas year or quarter two months' payment (the two most
    expensive months), for a month or day the whole payment; separately for the capacity fee
    and, once the capacity is booked (`ceghix` given), for the GfON."""
    two_months = result.instrument in TWO_MONTH_INSTRUMENTS
    capacity_guarantee = _two_largest(line.amount for line in result.invoice) if two_months else result.total
    if ceghix is None:
        return GuaranteeResult(result, result.total, capacity_guarantee)

    # Full use of the booked capacity, 24 hours every gas day: kWh/d x days / 1000 = MWh per month.
    rate = gfon_rate(ceghix)
    monthly = [result.capacity_kwh_d * line.days / 1000 * rate for line in result.invoice]
    gfon = round_minor(sum(monthly, Fraction(0)), result.currency)
    gfon_guarantee = round_minor(_two_largest(monthly), result.currency) if two_months else gfon
    return GuaranteeResult(result, result.total, capacity_guarantee, gfon, gfon_guarantee)


EUSTREAM_NOTE = """**How Eustream sets the financial guarantee** (Operational Order valid from 24 July 2025, section 7.6; the English version is for information only, the Slovak one is binding)

**How much** (7.6.2). The guarantee is worked out separately for the capacity fee and for the neutrality charge (GfON), and the two are added together:
- **Gas year or quarter** (longer than two months): two months' payment, the two most expensive months of the capacity fee, and the GfON of the two longest months (62 days, or 61 for April to June).
- **Month or day** (shorter than two months): the whole payment, the whole capacity fee and the whole GfON of the product.
- **Capacity auction:** this tab counts only the capacity fee, including any auction surcharge; the GfON is added once the capacity is booked.
- GfON per day = capacity in kWh/h × 24 / 1000 × (CEGHIX + 1) × 0.85 / 100 EUR, using the CEGHIX of the day before the booking.

**When** (3.3.1, 4.2.12, 7.6.6). The capacity is allocated, and the contract signed, only once the guarantee is in place; under a framework contract Eustream does not allocate a booking that would leave the guarantee below the required amount. At points to and from third countries and the domestic point, the guarantee is due within 15 calendar days of the request for annual and longer contracts and 7 days for short-term ones, and at least 3 business days before transmission starts.

**How long** (7.6.7, 7.6.9). A bank guarantee must be irrevocable and expire **no earlier than two months after the end of the contract**. The user keeps the guarantee at the required level for the whole contract; if Eustream draws on it, the user tops it up within **3 calendar days** (not needed when the guarantee already covers the whole payment). After all obligations are settled, Eustream pays back any unused pre-payment or cash collateral.

**Forms** (7.6.6): bank guarantee, pre-payment or cash collateral. Eustream may ask for a different amount after a credit check (7.6.5) and may reassess it during the contract (7.6.4); the imbalance guarantee (7.6.3) is not covered here.
"""

# GTC IV para. 15: how many of the first monthly invoices the security deposit covers (None = all of them).
GCA_FIRST_MONTHS = {MONTH: None, QUARTER: 2, GAS_YEAR: 3}

# GCA's commodity charge in EUR/MWh, from each date on: (valid from, entry rate, exit rate). Every change
# falls on the first of a month. Before the first date no rate is known and the charge counts as 0.
GCA_COMMODITY_RATES = (
    (date(2026, 1, 1), Fraction("0.03322"), Fraction("0.11963")),
    (date(2027, 1, 1), Fraction("0.07914"), Fraction("0.2586")),
)


def gca_commodity_rate(day: date, direction: str) -> Fraction:
    """The commodity charge in EUR/MWh valid on `day` at an entry or exit point; 0 before 1 January 2026."""
    rate = Fraction(0)
    for valid_from, entry, exit_ in GCA_COMMODITY_RATES:
        if day >= valid_from:
            rate = entry if direction == ENTRY else exit_
    return rate


def gca_commodity(result: FeeResult, lines) -> Fraction:
    """The exact commodity charge for invoice `lines`: full use of the capacity, 24 hours every gas day
    (kWh/d x days / 1000 = MWh), at the rate valid in each month."""
    return sum((result.capacity_kwh_d * line.days / 1000 * gca_commodity_rate(date(line.year, line.month, 1),
                                                                               result.point.direction)
                for line in lines), Fraction(0))


def gca_guarantee(result: FeeResult, ceghix: Fraction | None = None) -> GuaranteeResult:
    """Gas Connect Austria, GTC chapter IV para. 15: the fee of the first months of the service
    (a month: all of it; a quarter: the first two; a gas year: the first three), taken from the
    monthly invoice, plus the commodity charge on the volume of those months; no security deposit
    for a day, which the activation deposit covers. No GfON."""
    invoice = sorted(result.invoice, key=lambda line: (line.year, line.month))
    commodity = round_minor(gca_commodity(result, invoice), result.currency)
    if result.instrument == DAY:
        return GuaranteeResult(result, result.total, None, commodity_fee=commodity)
    covered = invoice[:GCA_FIRST_MONTHS[result.instrument]]
    guarantee = sum(line.amount for line in covered)
    commodity_guarantee = round_minor(gca_commodity(result, covered), result.currency)
    return GuaranteeResult(result, result.total, guarantee, commodity_fee=commodity,
                           commodity_fee_guarantee=commodity_guarantee)


GCA_NOTE = """**How Gas Connect Austria sets the security deposit** (General Terms and Conditions for Transmission Network Access, Annex 1 to the Frame Capacity Contract, version of 23 September 2013, chapter IV; the English version is for information only, the German one is binding)

**How much** (IV.15). The deposit depends on the term of the capacity contract, excluding the bank fees:
- **Month:** the whole fee for the service.
- **Quarter:** the fee for the **first two months** of the service.
- **Gas year:** the fee for the **first three months** of the service.
- **Day:** no security deposit; contracts of one day or less are covered by the activation deposit.
- This tab takes the fee from the monthly invoices, including any auction surcharge.

**Commodity charge.** The guarantee also covers GCA's commodity charge for the same months: the volume at full use of the capacity (capacity in kWh/h × 24 × days / 1000 MWh) times the rate in EUR/MWh. From 1 January 2026 it is **0.03322 at entry and 0.11963 at exit** points; from 1 January 2027 **0.07914 at entry and 0.2586 at exit**. No rate is known before 1 January 2026, so earlier months count as 0. The auction surcharge does not apply to it.

**Activation deposit** (IV.6–10). Before taking part in GCA's auctions, the user provides a one-off activation deposit of **EUR 100,000**: a bank guarantee unlimited in time (on GCA's sample) or a cash deposit, received at least **5 working days** before the first auction, and again after it has been drawn on. It must be kept at the full amount at all times, covers contracts of one day or less, and GCA may adjust the amount. It is not included in this tab's totals.

**When** (IV.13–14). The security deposit must be received no later than **5 working days after the capacity contract is concluded**.

**How long** (IV.13–14). The bank guarantee is returned, and the cash deposit repaid without interest, once the obligations under the capacity contract have been fully met.

**If missed** (IV.16). GCA may claim the activation deposit up to its full amount, the capacity contract ends at once, and the user may not take part in auctions again until it has met its obligations in full.

**Forms** (IV.12): bank guarantee (on GCA's sample) or cash deposit, at the user's choice.
"""

GCA_DAY_NOTE = ("Gas Connect Austria asks no security deposit for day contracts: they are covered by its one-off "
                "activation deposit of EUR 100,000, which is not included in the total.")

# FGSZ, GTC 4.d section 7.5 (applicable as of 1 October 2026). The volume fee and k were given by the user and
# apply on every date; there is no odourisation fee at the interconnection points the tab offers.
FGSZ_VOLUME_FEE = Fraction("29.22")  # HUF/MWh, at exit points only
FGSZ_K = Fraction("0.8005")  # the correction multiplier
FGSZ_VAT = Fraction(27, 100)  # always: the app is for a Hungarian network user
# The share of the product's capacity fee and of its volume fee that the contractual security covers.
FGSZ_CAPACITY_SHARE = {GAS_YEAR: Fraction(1, 12), QUARTER: Fraction(1, 3), MONTH: Fraction(1), DAY: Fraction(1)}
FGSZ_VOLUME_SHARE = {GAS_YEAR: Fraction(2, 12), QUARTER: Fraction(2, 3), MONTH: Fraction(1), DAY: Fraction(1)}


def fgsz_guarantee(result: FeeResult, ceghix: Fraction | None = None) -> GuaranteeResult:
    """FGSZ's contractual security, GTC 4.d 7.5: ((K+A) x share + F x volume share x k) x (1 + VAT), where K+A
    is the capacity fee with the auction surcharge and F the volume fee on the volume at full use of the capacity
    (exit points only). Each shown part is rounded to whole forints once, so the row adds up."""
    days = sum(line.days for line in result.invoice)
    mwh = result.capacity_kwh_d * days / 1000
    volume_fee = mwh * FGSZ_VOLUME_FEE if result.point.direction == EXIT else Fraction(0)
    capacity_part = round_minor(result.total * FGSZ_CAPACITY_SHARE[result.instrument], result.currency)
    volume_part = round_minor(volume_fee * FGSZ_VOLUME_SHARE[result.instrument] * FGSZ_K, result.currency)
    vat = round_minor((capacity_part + volume_part) * FGSZ_VAT, result.currency)
    return GuaranteeResult(result, result.total, capacity_part,
                           commodity_fee=round_minor(volume_fee, result.currency),
                           commodity_fee_guarantee=volume_part, vat=vat)


FGSZ_NOTE = """**How FGSZ sets the contractual security** (General Terms and Conditions for Network Usage Contracts, GTC 4.d, applicable as of 1 October 2026, chapter 7)

**How much** (7.5). Before the service starts, the network user provides a contractual security for each booking:
- **Gas year:** ((K + A) × 1/12 + 2 × F × 1/12 × k) × (1 + VAT): one twelfth of the yearly capacity fee and two twelfths of the volume fee.
- **Quarter:** ((K + A) × 1/3 + 2 × F × 1/3 × k) × (1 + VAT).
- **Month or day:** (K + A + F × k) × (1 + VAT).
- K is the capacity fee and A the auction fee (this tab's auction surcharge); F is the volume fee on the volume at full use of the capacity, **29.22 HUF/MWh** at exit points (none at entry points, and no odourisation fee at interconnection points); k, the correction multiplier FGSZ publishes for the gas year, is **80.05%**; VAT is **27%** (a Hungarian network user). This tab uses these values for every date.

**Fixed amounts, not in this tab's totals.** A **minimum guarantee of HUF 10,000,000** for the network usage framework contract (7.2), and, to bid in long-term and quarterly auctions, an **auction security of at least HUF 35,000,000** for the gas year (7.4.1).

**Risk classes** (7.4.1). FGSZ rates each network user as low, medium or high risk. While bidding, it locks the bid times a multiplier: long-term auctions 0.05, 0.0833 and 0.5; quarterly auctions 0.2, 0.33 and 1. A high-risk user also has, as additional security, 5/12 of the annual capacity and auction fee (long-term) or 2/3 of the quarterly fee for the next two quarters locked. None of this is included in this tab.

**When and how long** (7.4, 7.5). The auction security is due by 12:00 on the banking day before the auction. The contractual security must be in effect by the first day of the service period and stay valid at least **60 days after the service period**.

**Forms** (7.1): a bank guarantee from a bank rated at least BB (S&P, or the Moody's or Fitch equivalent), or a cash deposit, on which FGSZ pays no interest. Additional security (7.3), requested case by case, is not covered here.
"""

# NET4GAS's variable part at exit points, from its price calculator: OTE index (EUR/MWh) x 0.0009 x CZK per EUR
# x the volume in MWh at full use of the capacity. NET4GAS's calculator leaves it out of the credit exposure.
NET4GAS_VARIABLE_FACTOR = Fraction("0.0009")


def parse_ote(text) -> Fraction | FeeError:
    """A typed OTE index in EUR/MWh: a positive number, else the OTE message."""
    try:
        ote = parse_number(text)
    except ValueError:
        return FeeError(OTE_MESSAGE)
    return ote if ote > 0 else FeeError(OTE_MESSAGE)


def parse_czk_rate(text) -> Fraction | FeeError:
    """A typed CZK per EUR rate: a positive number, else the rate message (a blank box too)."""
    rate, _ = parse_fx_rate(text, CZK)
    return FeeError(CZK_RATE_MESSAGE) if rate is None else rate


def asks_variable_inputs(point: Point) -> bool:
    """A NET4GAS exit point, whose variable part needs the OTE index and a CZK per EUR rate."""
    return point.tso == NET4GAS and point.direction == EXIT


def net4gas_variable_fee(result: FeeResult, ote: Fraction, czk_rate: Fraction) -> int:
    """The variable part in haléře: the volume at full use of the capacity, 24 hours every gas day of the
    product (kWh/d x days / 1000 = MWh), x OTE index x 0.0009 x CZK per EUR, rounded once."""
    mwh = result.capacity_kwh_d * sum(line.days for line in result.invoice) / 1000
    return round_minor(mwh * ote * NET4GAS_VARIABLE_FACTOR * czk_rate, result.currency)


def net4gas_guarantee(result: FeeResult, ceghix: Fraction | None = None) -> GuaranteeResult:
    """NET4GAS, Network Code Annex 1 section 9.i: the transmission risk, the value of one monthly payment for
    the contracted capacity. A gas year or quarter takes its most expensive month from the invoice; a month or
    day is invoiced in one line, so it takes the whole fee. The variable part is 0 here (an entry point);
    `calculate_guarantee` sets it at an exit point. It is not secured, and there is no GfON or VAT."""
    guarantee = max(line.amount for line in result.invoice)
    return GuaranteeResult(result, result.total, guarantee, commodity_fee=0)


NET4GAS_NOTE = """**How NET4GAS sets the financial security** (Network Code of 7 December 2017, Annex No. 1, Conditions of Financial Eligibility of the Network User)

**How much** (9). NET4GAS does not ask a fixed deposit per contract. The network user must keep its **Credit Exposure**, the maximum possible debt towards NET4GAS less the securities it has provided, at or below the **Credit Limit** NET4GAS assigns to it. The maximum possible debt is the sum of three risks:
- **Transmission risk** (9.i): the value of the **monthly payment** for all contracted capacities. This is what this tab calculates for each booking: for a **gas year or quarter** the most expensive month of the invoice; for a **month or day** the whole fee, including any auction surcharge.
- **Daily auction risk** (9.ii): for each auction, the highest price of the user's bids times the lower of the bid capacities and the auctioned capacity. Not included in this tab.
- **Balancing-transmission risk** (9.iii): the lower of the user's contracted daily capacities at entry or at exit border points (in MWh) × 2 × 1.2 × the average fixed daily price of balancing gas of the previous month (ERO price decision); 0 with an Agreement on Imbalance Settlement. Not included in this tab.

**Variable part** (exit points). Besides the fixed capacity fee, NET4GAS charges at exit points a variable part on the volume at full use of the capacity: **OTE index (EUR/MWh) × 0.0009 × CZK per EUR × volume in MWh** (capacity in kWh/h × 24 × days / 1000). Type the OTE index and the exchange rate NET4GAS uses; it publishes both with its price calculator and updates them monthly. As in NET4GAS's own calculator, the variable part is shown but **not included in the credit exposure**, so it is not in the guarantee. Entry points have no variable part.

**VAT** (9). When NET4GAS must charge Czech VAT (21%), the debt is counted with VAT. This tab adds none, because cross-border transmission for a Hungarian network user is reverse-charged.

**Credit limit** (8). Based on the user's rating and equity: 20%, 10% or 5% of equity for ratings from AAA to AA-, A+ to A- and BBB+ to BBB- (S&P / Fitch, or the Moody's, Creditreform or D&B equivalent), and 0 below that; a higher limit after an extended economic analysis on request. The credit limit lowers the security actually needed; this tab does not subtract it.

**When** (3). The eligibility must be proven **2 calendar months before the first gas day** of the transmission, or **2 business days before** the booking or transfer when it is closer than that, and 2 business days before each auction bid.

**How long** (4, 5, 11). It is kept for the whole contract, always for at least the **next 90 calendar days**, and up to **2 calendar months after the contract ends**. Unused securities are returned within 10 business days of a request once all liabilities are settled.

**Forms** (10): an irrevocable and unconditional bank guarantee, or a guarantee from an eligible guarantor (on NET4GAS's sample), from an issuer rated at least BBB- / Baa3, or a security deposit to NET4GAS's bank account.
"""

# Bulgartransgaz, GTC chapter 8 (approved 15 September 2026): the share of the booked product's value, auction
# premium included, that is reserved from the credit limit (8.10), plus VAT, which 8.10 always includes.
BULGARTRANSGAZ_SHARE = {GAS_YEAR: Fraction(6, 100), QUARTER: Fraction(25, 100), MONTH: Fraction(70, 100),
                        DAY: Fraction(1)}
BULGARTRANSGAZ_VAT = Fraction(20, 100)
BUNDLED_NOTE = "Bundled capacity (Regulation (EU) 2017/459): only half of the auction premium counts in the guarantee."


def bulgartransgaz_guarantee(result: FeeResult, ceghix: Fraction | None = None,
                             counted: FeeResult | None = None) -> GuaranteeResult:
    """Bulgartransgaz, GTC 8.10: the product's value (capacity x price, plus the auction premium) times 6% for a
    gas year, 25% for a quarter, 70% for a month or 100% for a day, rounded to cents, plus 20% VAT on it, rounded
    once, so the row adds up. `counted` is the fee whose value is reserved when it differs from the shown one (a
    bundled booking, 8.11, counts half the premium); the capacity fee shown is always `result`'s."""
    value = (counted or result).exact_total
    reserved = round_minor(value * BULGARTRANSGAZ_SHARE[result.instrument], result.currency)
    vat = round_minor(minor_to_major(reserved, result.currency) * BULGARTRANSGAZ_VAT, result.currency)
    return GuaranteeResult(result, result.total, reserved, vat=vat)


BULGARTRANSGAZ_NOTE = """**How Bulgartransgaz sets the credit limit** (General Terms and Conditions to the Harmonized Contract for Access and Natural Gas Transport through Bulgartransgaz EAD Gas Transmission Network, approved on 15 September 2026, chapter 8)

**How much** (8.9–8.11). Every user keeps a credit limit with Bulgartransgaz, and can book capacity at the Regional Booking Platform (RBP) only up to the credit limit still available. For each allocated product, the RBP reserves (blocks) a share of the product's value, the booked capacity × the price of the product, **including VAT and the auction premium (with VAT)**:
- **Annual product (gas year):** **6%** of its value.
- **Quarter:** **25%**.
- **Month:** **70%**.
- **Day-ahead and within-day (day):** **100%**.
- **Bundled capacity** (8.11, auctions under Regulation (EU) 2017/459): only **half of the auction premium** counts. Tick "Bundled capacity" for such a booking.
- This tab takes the product's value from tab 2's fee, with the tariff valid during the product; 8.10 names the price on the auction date, which differs only if Bulgartransgaz changes its tariff in between. The VAT is always **20%**.

**Minimum** (8.2). The credit limit is at least **EUR 2,500** in total. It is not included in this tab's totals.

**Release** (8.14). The reserved amount is released within 2 days of the last monthly instalment of an annual or quarterly product, or of the payment of a monthly, day-ahead or within-day product, and of the auction premium, provided nothing is overdue. Secondary market transfers reserve the amounts from the acquiring user's credit limit (8.12–8.13).

**If drawn on** (7.11, 7.15, 8.15–8.18). If an invoice is unpaid 7 days after it was due, Bulgartransgaz may use the credit limit, after a two-day e-mail notice. The user restores it within **5 working days** of the notice, to at least the amounts required for its booked products. Otherwise Bulgartransgaz may interrupt transmission and terminate the contract.

**Forms** (8.1, 8.3–8.7). A cash deposit in EUR to Bulgartransgaz's account, a bank guarantee, or both. The bank guarantee is unconditional and irrevocable, in EUR, from an EU bank rated at least **B** (S&P or equivalent), on Bulgartransgaz's template, valid for at least **12 months**, and renewed at least **45 days** before it expires. Bulgartransgaz pays no interest on the deposit (8.20) and returns it within 5 working days of a request when nothing is due (8.21–8.23).
"""

def gascade_guarantee(result: FeeResult, ceghix: Fraction | None = None) -> GuaranteeResult:
    """A GASCADE row: its capacity fee only. GASCADE's deposit (GTC 36.6) is one amount for all of the shipper's
    bookings, so it is worked out for the whole list by `gascade_deposit`, not per row. No GfON, commodity fee or VAT."""
    return GuaranteeResult(result, result.total, None)


def _month_index(year: int, month: int) -> int:
    return year * 12 + month - 1


@dataclass(frozen=True)
class GascadeDeposit:
    """GASCADE's deposit as of month `as_of` (year, month), in euro cents."""

    as_of: tuple[int, int]
    past_months: int  # the months averaged in (a): up to 12, fewer since the first GASCADE charge, 0 with none
    past_charges: int  # the charges of those months
    twice_average: int  # (a): 2 x past_charges / past_months, rounded once; 0 when past_months is 0
    next_two_months: int  # (b): the charges of the two months after `as_of`

    @property
    def deposit(self) -> int:
        return max(self.twice_average, self.next_two_months)


def gascade_deposit(fees, as_of: tuple[int, int]) -> GascadeDeposit:
    """GTC 36.6 for all GASCADE bookings `fees` (`FeeResult`s, surcharge included) as of month `as_of`: the higher of
    (a) twice the average monthly capacity charges of the 12 months before `as_of`, or of the months since the first
    month with a charge when that is shorter, and (b) the charges of the two months after `as_of`. Each month's
    charges are the bookings' invoice lines of that month."""
    monthly: dict[int, int] = {}
    for result in fees:
        for line in result.invoice:
            key = _month_index(line.year, line.month)
            monthly[key] = monthly.get(key, 0) + line.amount
    now = _month_index(*as_of)
    used = [m for m, amount in monthly.items() if amount and m < now]  # every month of use before `as_of`
    first = max(min(used, default=now), now - 12)
    past_months = now - first
    past_charges = sum(monthly.get(m, 0) for m in range(first, now))
    twice_average = (round_minor(minor_to_major(2 * past_charges, "EUR") / past_months, "EUR")
                     if past_months else 0)
    next_two = monthly.get(now + 1, 0) + monthly.get(now + 2, 0)
    return GascadeDeposit(as_of, past_months, past_charges, twice_average, next_two)


GASCADE_DEPOSIT_NOTE = ("The higher of (a) and (b), in EUR, for the GASCADE rows of the list; it is added to the EUR "
                        "total's capacity fee guarantee and total guarantee. Only the listed bookings count.")

GASCADE_NOTE = """**How GASCADE sets the deposit** (General Terms & Conditions for Entry/Exit Contracts of GASCADE Gastransport GmbH dated 31 July 2024, applicable from 1 October 2024, Section 36; the English text is a convenience translation, the German version prevails)

**When it is asked** (36.1–36.2). GASCADE asks for a deposit, or an advance payment instead (36a), only in justified cases: for example when the shipper is significantly or repeatedly in arrears, or has no appropriate credit rating, i.e. none of S&P **BBB-**, Fitch **BBB-**, Moody's **Baa3**, Dun & Bradstreet **Risk Indicator 3** or Creditreform risk class **I or II** or better. The shipper can rebut a missing rating within 5 business days, e.g. with an auditor's certificate or a bank's confirmation of liquidity.

**How much** (36.6). The deposit is the **higher** of:
- **(a)** twice the average monthly capacity charges of the **past 12 months**; if the network use is shorter than 12 months, that shorter period is used;
- **(b)** the capacity charges of the **two following months**.

GASCADE applies this to **all of the shipper's bookings together**, so this tab works out **one deposit for all GASCADE rows of the list**, as of the month chosen in "Deposit as of" under the list: (a) uses the rows' monthly invoice amounts in the 12 months before that month (or the months since the first GASCADE month, when fewer), and (b) those in the two months after it, including any auction surcharge. The rows themselves show "–" as their guarantee; the deposit is shown under the totals and added to the EUR total. Only the listed bookings count: add past GASCADE bookings to the list for (a) to see them. Bookings starting later than the two following months count in neither part.

**New shippers** (36.6). For the first **6 months after admission**, the deposit is instead twice the average monthly capacity charges of the bookings **expected over 12 months**. This tab does not use that rule.

**No VAT.** This tab adds no VAT, because cross-border transmission for a Hungarian shipper is reverse-charged.

**When** (36.4, 36.7). The deposit is due within **7 business days** of GASCADE's request. GASCADE may limit bookings on the capacity platforms to what the deposits cover.

**How long** (36.5 d, 36.9–36.10). A guarantee is valid for at least **12 calendar months** and expires no later than **two months after the end of the contract**. If GASCADE draws on it, a new deposit is due within 7 days. GASCADE reviews the deposit every six months and returns what is no longer needed.

**Forms** (36.3, 36.5). An irrevocable, unconditional bank guarantee from a bank authorised in Germany and rated at least **A-** (S&P) or **A3** (Moody's), or from the German savings and cooperative bank sector; a corporate guarantee from a company rated as in 36.2, not above 10% of its liable equity; or, if GASCADE accepts, cash (with interest at the Bundesbank base rate) or an assignment of receivables. Instead of a deposit the shipper may choose monthly advance payments (36a).
"""

# Each supported TSO's guarantee rules in words, shown on tab 3 when the TSO is chosen.
GTS_MAX_MONTHS = 3  # Transmission Code Gas TSO, Annex 1 B1.5: three times the maximum monthly invoice


def gts_guarantee(result: FeeResult, ceghix: Fraction | None = None) -> GuaranteeResult:
    """Gasunie Transport Services, Transmission Code Gas TSO Annex 1 B1.5, for a recognised programme-responsible
    party: the exposure of a contract longer than three months is 3 x its maximum monthly invoice; a shorter one counts
    in proportion to its months, so the dearest invoice line (with the auction surcharge) times the invoice's months,
    at most 3: a gas year or quarter 3 x its dearest month, a month or a day its whole fee. No VAT (reverse charge
    for a Hungarian shipper), GfON or commodity fee."""
    exposure = max(line.amount for line in result.invoice) * min(GTS_MAX_MONTHS, len(result.invoice))
    return GuaranteeResult(result, result.total, exposure)



@dataclass(frozen=True)
class GtsExposure:
    """GTS's exposure as of month `as_of` (year, month): the GTS rows of that month's gas year, in euro cents."""

    as_of: tuple[int, int]
    gas_year: int  # the start year of the gas year that holds `as_of`
    rows: int  # the GTS rows counted: those starting in that gas year
    exposure: int  # the sum of their guarantees


def gts_exposure(results, as_of: tuple[int, int]) -> GtsExposure:
    """The exposure for all GTS rows `results` (`GuaranteeResult`s) as of month `as_of`: only the rows of the gas year
    holding `as_of` count (each with its own 3 x the dearest month, or its whole fee), so the bookings of other gas
    years are not added to it."""
    gas_year = periods.gas_year_start_year(date(as_of[0], as_of[1], 1))
    counted = [r for r in results if periods.gas_year_start_year(r.fee.start) == gas_year]
    return GtsExposure(as_of, gas_year, len(counted), sum(r.total_guarantee for r in counted))


GTS_EXPOSURE_NOTE = ("The GTS rows of the chosen month's gas year (1 October to 30 September), each with its own "
                     "guarantee, in EUR; this amount, not every GTS row, goes into the EUR total's capacity fee "
                     "guarantee and total guarantee. Only the listed bookings count.")

GTS_NOTE = """**How Gasunie Transport Services sets the financial security** (Transmission Code Gas TSO, valid from 3 June 2020, Annex 1 Creditworthiness requirements; GTS's English translation, only the decisions of the Dutch Authority for Consumers and Markets (ACM) are binding)

**How much** (B1.5). GTS does not ask a fixed deposit per contract. It compares the shipper's **exposure** with the **credit limit** it assigns. The exposure from contracting entry and exit capacity is, for a recognised programme-responsible party (shipper), **3 × the maximum monthly invoice** for a contract of more than three months; a shorter contract counts in proportion to its length compared with three months. This tab works out that exposure for each booking, from the monthly invoice including any auction surcharge, and counts in the total only the bookings of **one gas year**, the one holding the month chosen in "Exposure as of" under the list (in December 2026, gas year 2026/27; in October 2027, gas year 2027/28):
- **Gas year or quarter:** 3 × its most expensive month.
- **Month or day:** the whole fee.
- An **end user with exit capacity** counts 3 × the maximum monthly invoice **minus €20,000 per month**; this tab uses the shipper's formula.
- B1.5 counts the invoice **including VAT**. This tab adds none, because cross-border transmission for a Hungarian shipper is reverse-charged.
- Invoices past due for more than two months, and the **balancing exposure** (imbalance, WDM transactions, allocation deviations, the Linepack Flexibility Service), add to the exposure; they are not included in this tab.

**Credit limit and risk category** (B1.1–B1.3, B1.6). GTS assigns a risk category from the lower of the Moody's and S&P ratings, or the last three years' annual accounts: **low** (A or better), **medium** (Baa1/Baa2, BBB+/BBB) or **high** (Baa3/BBB- or lower, or no rating or accounts). The initial credit limit is **6%** (low) or **3%** (medium) of shareholders' equity minus intangible fixed assets, raised or lowered by 10% for a positive or negative net profit and by 5% for a positive or negative operating cash flow; GTS charges a standard **€100,000** imbalance reservation against it. A **high-risk** party's credit limit equals the financial security it provides. This tab does not subtract any credit limit.

**When** (B1.4, B1.10). A high-risk party must provide financial security; a low or medium-risk party may provide more to raise its credit limit. Contracts can be concluded only up to the credit limit, which must at least cover the exposure; additional security is due immediately when the exposure exceeds it (and within five business days of GTS's request after a significant deterioration, B1.8). An end user with exit capacity provides it no later than two months before the contract starts. If the exposure exceeds the credit limit, GTS may reject nominations, and a substantial excess (EUR 100,000 or more, over 5%, or for over 24 hours) may cost the licence.

**How long** (B1.4). The financial security must stay valid for at least **4 months after the contract expires**.

**Forms** (B1.4). GTS publishes the accepted types of financial security on its website.
"""


GUARANTEE_NOTES: dict[str, str] = {
    EUSTREAM: EUSTREAM_NOTE,
    GCA: GCA_NOTE,
    FGSZ: FGSZ_NOTE,
    NET4GAS: NET4GAS_NOTE,
    BULGARTRANSGAZ: BULGARTRANSGAZ_NOTE,
    GASCADE: GASCADE_NOTE,
    GTS: GTS_NOTE,
}


GUARANTEE_RULES: dict[str, Callable[[FeeResult, Fraction | None], GuaranteeResult]] = {
    EUSTREAM: eustream_guarantee,
    GCA: gca_guarantee,
    FGSZ: fgsz_guarantee,
    NET4GAS: net4gas_guarantee,
    BULGARTRANSGAZ: bulgartransgaz_guarantee,
    GASCADE: gascade_guarantee,
    GTS: gts_guarantee,
}

# TSOs whose guarantee depends on the stage (and, once booked, on the CEGHIX); tab 3 asks for both only for them.
STAGED_TSOS = frozenset({EUSTREAM})


def asks_bundled(point: Point) -> bool:
    """A Bulgartransgaz point, whose guarantee counts half the auction premium for bundled capacity (8.11)."""
    return point.tso == BULGARTRANSGAZ


def is_gca_day(point: Point, instrument: str) -> bool:
    """A booking for which GCA asks no security deposit, so tab 3 shows the activation deposit note."""
    return point.tso == GCA and instrument == DAY


def calculate_guarantee(
    table: TariffTable,
    point: Point,
    instrument: str,
    start: date,
    end: date,
    capacity_text,
    capacity_unit: str,
    stage: str | None,
    ceghix_text=None,
    surcharge_text=None,
    ote_text=None,
    czk_rate_text=None,
    bundled: bool = False,
) -> GuaranteeResult | FeeError:
    """The guarantee for one booking at `point` (a TSO in `GUARANTEE_RULES`); `ceghix_text`
    is read only for booked capacity. The auction surcharge (`surcharge_text`, in %) raises the
    capacity fee and so its guarantee, at either stage; the GfON does not depend on it.
    The stage matters only for a TSO in `STAGED_TSOS`; for the others it and the CEGHIX are ignored.
    The OTE index and CZK per EUR rate are read only at a NET4GAS exit point, for its variable part.
    `bundled` matters only at a Bulgartransgaz point: its guarantee then counts half the surcharge."""
    staged = point.tso in STAGED_TSOS
    if staged and stage not in STAGES:
        raise ValueError(f"Unknown stage {stage!r}")
    rule = GUARANTEE_RULES[point.tso]
    result = calculate_fee(table, point, instrument, start, end, capacity_text, capacity_unit)
    if isinstance(result, FeeError):
        return result
    surcharge = parse_surcharge(surcharge_text)
    if isinstance(surcharge, FeeError):
        return surcharge
    base, result = result, with_surcharge(result, surcharge)
    ceghix = None
    if staged and stage == BOOKED:
        ceghix = parse_ceghix(ceghix_text)
        if isinstance(ceghix, FeeError):
            return ceghix
    guarantee = replace(rule(result, ceghix), surcharge=surcharge)
    if bundled and asks_bundled(point):
        counted = with_surcharge(base, surcharge / 2)
        guarantee = replace(bulgartransgaz_guarantee(result, counted=counted), surcharge=surcharge)
    if asks_variable_inputs(point):
        ote = parse_ote(ote_text)
        if isinstance(ote, FeeError):
            return ote
        czk_rate = parse_czk_rate(czk_rate_text)
        if isinstance(czk_rate, FeeError):
            return czk_rate
        guarantee = replace(guarantee, commodity_fee=net4gas_variable_fee(result, ote, czk_rate))
    return guarantee
