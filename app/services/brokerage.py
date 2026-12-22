"""Brokerage (#1696): how a deal's commission is divided.

The commission statement is worked out here, from the deal, the plan of each
agent on it, and what each agent has already brought in during their plan
year. Nothing is posted: brokerage_closing.py posts what this says, and the
deal's page and the printed pages show it, line by line, so a broker can
check it with a calculator.

In order, for each agent on the deal:

1. their part of the side's commission (the deal's percent for them; the
   last agent takes the odd cent);
2. less what their plan takes before the split: referral fees, unless the
   plan says otherwise, then the plan's fees in their order;
3. what is left is split at the plan's percent, or at the tier the plan year
   has reached. The company's part stops at the plan's cap; past it the rest
   is the agent's;
4. less what the plan takes after the split, from the agent's share or from
   the company's;
5. less what the agent owes the brokerage, oldest first, never past what is
   left. What is not taken stays owed.

A fee with no one to pay is the company's to keep. The company's share is
what remains, so the statement always adds back up to the commission.

Tiers and caps count the plan year's closed deals each time (year_to_date),
never a running counter, so a deal reopened and corrected cannot leave one
wrong. No figure here comes from SlowBooks Pro: percents, tiers, caps and
fees are all the brokerage's own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.models.brokerage import (
    AgentCharge,
    BrokerageAgent,
    BrokerageDeal,
    CommissionPlan,
    DealAgent,
)
from app.models.invoices import InvoiceStatus
from app.services.accounting import _q
from app.services.bank_register import date_text

ZERO = Decimal("0")
HUNDRED = Decimal("100")

SIDE_WORDS = {"listing": "Listing side", "buyer": "Buyer side", "both": "Both sides"}
LEASE_SIDE_WORDS = {**SIDE_WORDS, "buyer": "Tenant side"}
STATUS_WORDS = {
    "pending": "Pending",
    "closed": "Closed",
    "fell_through": "Fell through",
}


class BrokerageProblem(ValueError):
    """A sentence for the person: why the statement can't be worked out, or
    why the deal can't close."""


def dec(value) -> Decimal:
    return Decimal(str(value or 0))


def usd(value) -> str:
    amount = _q(value)
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


def pct(value) -> str:
    """70, 2.5, 33.3333: a percent as it was typed."""
    return f"{format(dec(value).normalize(), 'f')}%"


def side_words(deal: BrokerageDeal) -> str:
    words = LEASE_SIDE_WORDS if deal.deal_type == "lease" else SIDE_WORDS
    return words[deal.side]


# ---------------------------------------------------------------------------
# The plan year, and what an agent has brought in during it
# ---------------------------------------------------------------------------


def plan_year(agent: BrokerageAgent, on: date) -> tuple[date, date]:
    """The first and last day of the agent's plan year that holds ``on``."""
    month, day = agent.plan_year_month or 1, agent.plan_year_day or 1
    start = date(on.year, month, day)
    if start > on:
        start = date(on.year - 1, month, day)
    return start, date(start.year + 1, month, day) - timedelta(days=1)


@dataclass(frozen=True)
class YearToDate:
    start: date
    end: date
    commission: Decimal  # brought in and split, on deals before this one
    company_share: Decimal  # the company's part of those splits


def year_to_date(
    db: Session,
    agent: BrokerageAgent,
    on: date,
    deal: Optional[BrokerageDeal] = None,
) -> YearToDate:
    """What the agent's closed deals of the plan year add up to, before
    ``deal`` closing on ``on`` (every one up to that day without a deal),
    with the opening figures when they belong to the same plan year."""
    start, end = plan_year(agent, on)
    q = _closed_rows(db, agent, start, end)
    if deal is not None and deal.id is not None:
        q = q.filter(BrokerageDeal.id != deal.id)
    before = BrokerageDeal.closed_date <= on
    if deal is not None and deal.close_seq is not None:
        # a deal closed again keeps its place among the ones of its day
        before = or_(
            BrokerageDeal.closed_date < on,
            and_(
                BrokerageDeal.closed_date == on,
                BrokerageDeal.close_seq < deal.close_seq,
            ),
        )
    commission, company = (
        q.filter(before)
        .with_entities(
            func.sum(DealAgent.split_commission),
            func.sum(DealAgent.split_company_share),
        )
        .one()
    )
    commission, company = dec(commission), dec(company)
    if agent.opening_date is not None and start <= agent.opening_date <= end:
        commission += dec(agent.opening_commission)
        company += dec(agent.opening_company_share)
    return YearToDate(start, end, _q(commission), _q(company))


def _closed_rows(db: Session, agent: BrokerageAgent, start: date, end: date):
    return (
        db.query(DealAgent)
        .join(BrokerageDeal, DealAgent.deal_id == BrokerageDeal.id)
        .filter(
            DealAgent.agent_id == agent.id,
            BrokerageDeal.status == "closed",
            BrokerageDeal.closed_date >= start,
            BrokerageDeal.closed_date <= end,
        )
    )


def deals_after(
    db: Session, agent: BrokerageAgent, on: date, deal: BrokerageDeal
) -> list[BrokerageDeal]:
    """The agent's deals of the same plan year closed after this one: their
    tier and cap were worked out from the totals as they stood then."""
    _start, end = plan_year(agent, on)
    rows = _closed_rows(db, agent, on, end).filter(BrokerageDeal.id != deal.id)
    out = []
    for row in rows:
        other = row.deal
        same_day = other.closed_date == on
        if same_day and (
            deal.close_seq is None or (other.close_seq or 0) < deal.close_seq
        ):
            continue
        out.append(other)
    return sorted(out, key=lambda d: (d.closed_date, d.close_seq or 0))


# ---------------------------------------------------------------------------
# What an agent owes
# ---------------------------------------------------------------------------


def billed(charge: AgentCharge) -> Decimal:
    """What of a charge stands on an invoice; a void invoice bills nothing."""
    if charge.invoice is None or charge.invoice.status == InvoiceStatus.VOID:
        return ZERO
    return dec(charge.billed_amount)


def taken(charge: AgentCharge) -> Decimal:
    return sum((dec(t.amount) for t in charge.taken), ZERO)


def still_owed(charge: AgentCharge) -> Decimal:
    return _q(dec(charge.amount) - taken(charge) - billed(charge))


def open_charges(agent: BrokerageAgent, on: Optional[date] = None):
    """(charge, what is still owed on it), oldest first; dated on or before
    ``on`` when given."""
    out = []
    for charge in sorted(agent.charges, key=lambda c: (c.date, c.id)):
        if on is not None and charge.date > on:
            continue
        owed = still_owed(charge)
        if owed > 0:
            out.append((charge, owed))
    return out


# ---------------------------------------------------------------------------
# The split
# ---------------------------------------------------------------------------


def percent_at(plan: CommissionPlan, brought_in: Decimal) -> Decimal:
    """The agent's percent once this much is brought in in the plan year."""
    percent = dec(plan.agent_percent)
    for tier in sorted(plan.tiers, key=lambda t: dec(t.threshold)):
        if brought_in >= dec(tier.threshold):
            percent = dec(tier.agent_percent)
    return percent


def split_parts(
    plan: CommissionPlan, commission: Decimal, brought_in: Decimal
) -> list[tuple[Decimal, Decimal]]:
    """(amount, the agent's percent of it): one part, or one for each tier
    the deal passes through where the plan splits the deal at a tier."""
    if plan.tier_method == "next_deal" or not plan.tiers:
        return [(commission, percent_at(plan, brought_in))]
    parts: list[tuple[Decimal, Decimal]] = []
    left, at = commission, brought_in
    steps = sorted(dec(t.threshold) for t in plan.tiers)
    while left > 0:
        nxt = next((s for s in steps if s > at), None)
        part = left if nxt is None else min(left, nxt - at)
        percent = percent_at(plan, at)
        if parts and parts[-1][1] == percent:
            parts[-1] = (parts[-1][0] + part, percent)
        else:
            parts.append((part, percent))
        left, at = left - part, at + part
    return parts or [(ZERO, percent_at(plan, brought_in))]


# ---------------------------------------------------------------------------
# The statement
# ---------------------------------------------------------------------------


def gross_commission(deal: BrokerageDeal) -> Decimal:
    if deal.commission_amount is not None:
        return _q(deal.commission_amount)
    return _q(dec(deal.price) * dec(deal.commission_percent) / HUNDRED)


def _gross_words(deal: BrokerageDeal) -> str:
    if deal.commission_amount is not None:
        return "Commission on this side"
    base = "rent" if deal.deal_type == "lease" else "price"
    return (
        f"Commission on this side, {pct(deal.commission_percent)} of the "
        f"{base} of {usd(deal.price)}"
    )


def _shares(total: Decimal, percents: list[Decimal]) -> list[Decimal]:
    """``total`` in parts by percent, the last taking the odd cent."""
    parts = [_q(total * p / HUNDRED) for p in percents[:-1]]
    return parts + [_q(total - sum(parts, ZERO))]


def _s(amount: Decimal) -> str:
    return f"{_q(amount):.2f}"


class _AgentPart:
    """One agent's part of the statement, built up line by line."""

    def __init__(self, row: DealAgent):
        self.row = row
        self.agent = row.agent
        self.name = row.agent.name
        self.plan = row.plan or row.agent.plan
        if self.plan is None:
            raise BrokerageProblem(
                f"{self.name} has no commission plan. Choose one on the agent, or "
                "on this deal."
            )
        self.lines: list[dict] = []
        self.company_lines: list[dict] = []
        self.payables: list[dict] = []
        self.notes: list[str] = []

    def line(self, label: str, amount: Decimal, kind: str = "line") -> None:
        self.lines.append({"label": label, "amount": _s(amount), "kind": kind})

    def company(self, label: str, amount: Decimal) -> None:
        if amount:
            self.company_lines.append(
                {"label": label, "amount": _s(amount), "kind": "line"}
            )

    def fee_payee(self, fee) -> Optional[tuple[int, str, str, str]]:
        """(vendor id, name, what the bill's line says, account) of a plan's
        fee; None when the company keeps it."""
        if fee.kind == "team":
            lead = self.agent.team.lead
            return lead.vendor_id, lead.name, f"{fee.name} from {self.name}", "agent"
        if fee.payee is None:
            return None
        return fee.payee_vendor_id, fee.payee.name, f"{fee.name}, {self.name}", "fee"

    def takes(self, fee) -> bool:
        """A team split applies to an agent on a team someone else leads."""
        if fee.kind != "team":
            return True
        team = self.agent.team
        if team is None:
            self.notes.append(f"{fee.name} is not taken: {self.name} is on no team.")
        elif team.lead is None:
            raise BrokerageProblem(
                f"{self.name}'s plan has a team split, and the team {team.name} has "
                "no lead to pay it to. Mark the agent who leads it."
            )
        elif team.lead.id == self.agent.id:
            self.notes.append(
                f"{fee.name} is not taken: {self.name} leads the team {team.name}."
            )
        else:
            return True
        return False

    def fees(self, timing: str, left: Decimal, whole: Decimal) -> Decimal:
        """Take the plan's fees of this timing out of ``left``, in order."""
        for fee in self.plan.fees:
            if fee.timing != timing or not self.takes(fee):
                continue
            if fee.amount is not None:
                amount, words = _q(fee.amount), fee.name
            else:
                base = left if fee.percent_of == "remaining" else whole
                amount = _q(max(base, ZERO) * dec(fee.percent) / HUNDRED)
                words = f"{fee.name}, {pct(fee.percent)} of {usd(base)}"
            if not amount:
                continue
            payee = self.fee_payee(fee)
            if payee is not None:
                words += f", to {payee[1]}"
                self.payable(payee[0], payee[1], payee[2], amount, payee[3])
            if timing == "company_share":
                self.company(f"Less {words}", -amount)
            else:
                self.line(f"Less {words}", -amount)
                if payee is None:
                    self.company(f"{fee.name} from {self.name}", amount)
            left -= amount
        return left

    def payable(self, vendor_id, name, label, amount, account, direct=False) -> None:
        if amount:
            self.payables.append(
                {
                    "vendor_id": vendor_id,
                    "name": name,
                    "label": label,
                    "amount": _s(amount),
                    "account": account,
                    "paid_at_closing": bool(direct),
                }
            )

    def referrals(self, timing: str, left: Decimal, parts: list) -> Decimal:
        if self.plan.referral_timing != timing:
            return left
        for name, amount in parts:
            if not amount:
                continue
            words = f"Less referral fee to {name}"
            if timing == "company_share":
                self.company(words, -amount)
            else:
                self.line(words, -amount)
            left -= amount
        return left

    def split(self, commission: Decimal, ytd: YearToDate) -> tuple[Decimal, Decimal]:
        """(the agent's share, the company's) of the commission to split."""
        plan = self.plan
        parts = split_parts(plan, commission, ytd.commission)
        amounts = [_q(part * percent / HUNDRED) for part, percent in parts]
        for (part, percent), amount in zip(parts, amounts):
            self.line(f"{self.name}'s share, {pct(percent)} of {usd(part)}", amount)
        agent = sum(amounts, ZERO)
        company = _q(commission - agent)
        if plan.cap_amount is not None:
            room = max(ZERO, _q(dec(plan.cap_amount) - ytd.company_share))
            if company > room:
                back = _q(company - room)
                self.line(
                    f"Past the company's cap of {usd(plan.cap_amount)} for the plan "
                    f"year ({usd(ytd.company_share)} kept before this deal)",
                    back,
                )
                agent, company = agent + back, room
        self.company(f"Company's share of {self.name}'s split", company)
        return _q(agent), _q(company)


def _too_much(what: str, name: str, available: Decimal) -> BrokerageProblem:
    return BrokerageProblem(
        f"{what} come to more than {name}'s {usd(available)}. Check the plan's "
        "fees, or the deal's commission and referral fees."
    )


def _agent_statement(
    db: Session,
    deal: BrokerageDeal,
    row: DealAgent,
    on: date,
    whole: Decimal,
    referral_parts: list[tuple[str, Decimal]],
) -> tuple[_AgentPart, dict]:
    part = _AgentPart(row)
    ytd = year_to_date(db, part.agent, on, deal)
    part.line(
        f"{part.name}'s part of the commission, {pct(row.share_percent)}",
        whole,
        "subtotal",
    )
    left = part.referrals("before_split", whole, referral_parts)
    left = part.fees("before_split", left, whole)
    if left < 0:
        raise _too_much("The fees before the split", part.name, whole)
    to_split = left
    if to_split != whole:
        part.line("Commission to split", to_split, "subtotal")
    share, company = part.split(to_split, ytd)
    if share != dec(part.lines[-1]["amount"]):
        part.line(f"{part.name}'s share", share, "subtotal")
    left = part.referrals("agent_share", share, referral_parts)
    left = part.fees("agent_share", left, whole)
    if left < 0:
        raise _too_much("The fees after the split", part.name, share)
    part.fees(
        "company_share",
        part.referrals("company_share", company, referral_parts),
        whole,
    )
    limit = left if row.charges_limit is None else min(left, dec(row.charges_limit))
    charges = []
    for charge, owed in open_charges(part.agent, on):
        amount = min(owed, limit)
        if amount <= 0:
            break
        limit -= amount
        left -= amount
        part.line(
            f"Less {charge.description}, owed since {date_text(charge.date)}", -amount
        )
        charges.append(
            {
                "charge_id": charge.id,
                "description": charge.description,
                "amount": _s(amount),
            }
        )
    net = _q(left)
    part.line(f"Net to {part.name}", net, "total")
    part.payable(
        part.agent.vendor_id,
        part.name,
        "Commission",
        net,
        "agent",
        row.paid_at_closing,
    )
    return part, {
        "deal_agent_id": row.id,
        "agent_id": part.agent.id,
        "vendor_id": part.agent.vendor_id,
        "name": part.name,
        "license_number": part.agent.license_number,
        "plan_name": part.plan.name,
        "share_percent": format(dec(row.share_percent).normalize(), "f"),
        "plan_year_start": ytd.start.isoformat(),
        "plan_year_end": ytd.end.isoformat(),
        "year_commission_before": _s(ytd.commission),
        "year_company_share_before": _s(ytd.company_share),
        "lines": part.lines,
        "notes": part.notes,
        "split_commission": _s(to_split),
        "split_company_share": _s(company),
        "charges": charges,
        "charges_total": _s(sum((dec(c["amount"]) for c in charges), ZERO)),
        "net": _s(net),
        # the company's part of this agent's side of the deal, after the fees
        # it pays and with the ones it keeps
        "company_share": _s(sum((dec(x["amount"]) for x in part.company_lines), ZERO)),
        "paid_at_closing": bool(row.paid_at_closing),
    }


def statement(db: Session, deal: BrokerageDeal, on: date) -> dict:
    """The deal's commission statement if it closed on ``on``. Amounts are
    strings to the cent, so what a closing keeps is what it posted."""
    gross = gross_commission(deal)
    if gross <= 0:
        raise BrokerageProblem(
            "Enter the deal's commission, as a percent of the price or as an amount, "
            "before closing it."
        )
    if not deal.agents:
        raise BrokerageProblem("Put at least one agent on the deal.")
    percents = [dec(a.share_percent) for a in deal.agents]
    if sum(percents, ZERO) != HUNDRED:
        raise BrokerageProblem(
            f"The agents' percents add up to {pct(sum(percents, ZERO))}. They must "
            "add up to 100%."
        )
    referrals, per_agent = [], [[] for _ in deal.agents]
    for r in deal.referrals:
        amount = (
            _q(r.amount)
            if r.amount is not None
            else _q(gross * dec(r.percent) / HUNDRED)
        )
        name = r.vendor.name
        referrals.append(
            {
                "vendor_id": r.vendor_id,
                "name": name,
                "label": (
                    f"Referral fee to {name}"
                    if r.amount is not None
                    else f"Referral fee to {name}, {pct(r.percent)} of {usd(gross)}"
                ),
                "amount": _s(amount),
                "account": "referral",
                "paid_at_closing": bool(r.paid_at_closing),
            }
        )
        for mine, share in zip(per_agent, _shares(amount, percents)):
            mine.append((name, share))
    if sum((dec(r["amount"]) for r in referrals), ZERO) > gross:
        raise BrokerageProblem(
            f"The referral fees come to more than the commission of {usd(gross)}."
        )
    agents, payables, company_lines, warnings = [], [], [], []
    payables += [r for r in referrals if dec(r["amount"])]
    for row, whole, mine in zip(deal.agents, _shares(gross, percents), per_agent):
        part, out = _agent_statement(db, deal, row, on, whole, mine)
        agents.append(out)
        payables += part.payables
        company_lines += part.company_lines
        later = deals_after(db, part.agent, on, deal)
        if later:
            warnings.append(
                f"{part.name} has deals in this plan year that closed after this "
                f"one: {', '.join(d.property_address for d in later)}. Their tier "
                "and cap were worked out without it. Reopen and close each again, "
                "oldest first, if this deal changes them."
            )
    company = sum((dec(x["amount"]) for x in company_lines), ZERO)
    charges = sum((dec(a["charges_total"]) for a in agents), ZERO)
    paid_out = sum((dec(p["amount"]) for p in payables), ZERO)
    # the statement's own proof: every dollar of the commission is somewhere
    if _q(company + charges + paid_out) != gross:
        raise AssertionError(
            f"commission statement does not add up: {company} + {charges} + "
            f"{paid_out} is not {gross}"
        )
    direct = sum((dec(p["amount"]) for p in payables if p["paid_at_closing"]), ZERO)
    from_trust = _q(dec(deal.commission_from_trust))
    if from_trust > gross - direct:
        raise BrokerageProblem(
            f"The commission from trust, {usd(from_trust)}, is more than the "
            f"{usd(gross - direct)} the brokerage receives on this deal."
        )
    if company < 0:
        warnings.append(
            f"The company's share is {usd(company)}: the fees it pays on this deal "
            "are more than it keeps."
        )
    return {
        "date": on.isoformat(),
        "gross": _s(gross),
        "gross_label": _gross_words(deal),
        "referrals": referrals,
        "agents": agents,
        "payables": payables,
        "company_lines": company_lines,
        "company_share": _s(company),
        "charges_total": _s(charges),
        "paid_at_closing": _s(direct),
        "to_brokerage": _s(gross - direct),
        # of that, what is taken from the money the brokerage holds for the
        # deal; the closing company pays the rest
        "from_trust": _s(from_trust),
        "from_closing": _s(gross - direct - from_trust),
        "warnings": warnings,
    }
