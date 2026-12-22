"""Illinois: 68 Ill. Adm. Code 1450.750 (Special Accounts) and 1450.755
(Recordkeeping), both as amended at 49 Ill. Reg. 9512, effective July 7, 2025.

Built from the text of those two Sections and nothing else. Each behavior
names its subsection; one with no Section number is of 1450.750. What
happened before the effective date is not measured against them.

The rule leaves some questions to the broker: what the contract says about
the money, whether a direction or a release is complete, whether there is a
dispute. Here the broker records the answer, and the dates follow from it.
"""

from __future__ import annotations

from datetime import date, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.models.banking import Reconciliation, ReconciliationStatus
from app.models.brokerage import (
    BrokerageDeal,
    TrustAccount,
    TrustEntry,
    TrustOwnEntry,
    TrustStatement,
)
from app.services import trust
from app.services.bank_check_details import describe
from app.services.bank_register import date_text as day_text
from app.services.brokerage import dec, usd
from app.services.trust_rules import records
from app.services.trust_rules.base import Context, Item, Record, StateRule

EFFECTIVE = date(2025, 7, 7)


def _dated(
    ctx: Context, start: date, what: str, cite: str, done: Optional[date] = None
) -> Optional[Item]:
    """An item due the business day after ``start``; None when it was done in
    time. ``what`` reads "The commission ... out of trust"."""
    due = ctx.days.next_after(start)
    skipped = ctx.days.friday_note(start, due)
    aside = (
        f" {day_text(skipped)} is counted as a holiday, observed that Friday; if "
        "your bank was open, it was due then."
        if skipped
        else ""
    )
    if done is not None:
        if done <= due:
            return None
        return Item(
            "past",
            f"{what} was due by {day_text(due)} and was done on "
            f"{day_text(done)}.{aside}",
            cite,
            due,
        )
    if ctx.today > due:
        return Item("late", f"{what} was due by {day_text(due)}.{aside}", cite, due)
    return Item("due", f"{what} is due by {day_text(due)}.{aside}", cite, due)


# ---------------------------------------------------------------------------
# A deal
# ---------------------------------------------------------------------------


def _deposit(deal: BrokerageDeal, e: TrustEntry, ctx: Context) -> Optional[Item]:
    """(d)(1): in the escrow account no later than the next business day (A)
    following the transaction, which exists once the contract is accepted and
    signed or the lease is agreed to, (a)(1), or (B) after receipt, per the
    terms of the contract. (d)(2): a day the bank is closed moves it to the
    next day the bank is open."""
    cite = "1450.750(d)(1)-(2)"
    what = (
        f"Depositing the {usd(e.amount)} received from {e.party} on "
        f"{day_text(e.date)}"
    )
    clock = e.deposit_clock
    if clock is None and deal.contract_date is not None:
        # money that came first waits for the contract; money that came after
        # it can only be timed from the day it came
        clock = "contract" if e.date <= deal.contract_date else "receipt"
    if clock == "receipt":
        start = e.date
    elif clock == "contract" and deal.contract_date is not None:
        start = max(deal.contract_date, e.date)
    else:
        # in time whichever of the two it runs from
        if e.deposited_date and e.deposited_date <= ctx.days.next_after(e.date):
            return None
        made = (
            "the lease was agreed to"
            if deal.deal_type == "lease"
            else ("the contract was accepted and signed")
        )
        return Item(
            "todo",
            f"{what} is timed from the day {made}, or from the day the money was "
            "received if the contract says so. Enter the contract date on the deal, "
            "or choose which it is on the receipt.",
            cite,
        )
    return _dated(ctx, start, what, cite, e.deposited_date)


def _cash(e: TrustEntry) -> Optional[Item]:
    # (c): a receipt to the payor of any cash, and a copy of it kept
    if e.paid_by != "cash" or e.receipt_given_date:
        return None
    return Item(
        "todo",
        f"{e.party} paid {usd(e.amount)} in cash on {day_text(e.date)}. Give the "
        "payer a receipt and keep a copy: print one from that row, then enter the "
        "day it was given.",
        "1450.750(c)",
    )


def _disputed_on(deal: BrokerageDeal, day: date) -> bool:
    return bool(
        deal.disputed_date
        and deal.disputed_date <= day
        and (deal.dispute_outcome_date is None or day < deal.dispute_outcome_date)
    )


def _directed_by(deal: BrokerageDeal, day: date) -> bool:
    """Whether what the broker recorded lets money out on a day before the
    deal closed or ended: (g)(6) written direction, (g)(7) a signed contract's
    own terms, (g)(8) a court order."""
    return bool(
        deal.direction_kind and deal.direction_date and deal.direction_date <= day
    )


def _closed_on(deal: BrokerageDeal) -> Optional[date]:
    """A reopened deal still has the day it was closed before."""
    return deal.closed_date if deal.status == "closed" else None


def _scheduled_closing(deal: BrokerageDeal) -> Optional[date]:
    days = [d for d in (deal.expected_closing_date, _closed_on(deal)) if d]
    return min(days) if days else None


def _payment(deal: BrokerageDeal, e: TrustEntry, ctx: Context) -> Optional[Item]:
    """What a payment already made has to answer for."""
    paid = f"{usd(e.amount)} was paid to {e.party} on {day_text(e.date)}"
    if _disputed_on(deal, e.date):
        return Item(
            "past",
            f"{paid}, while the money was in dispute.",
            "1450.750(h)(1)",
        )
    # (f): on deposit until the transaction is consummated or terminated,
    # except as (g) allows
    if deal.status == "closed":
        early = e.date < deal.closed_date
    elif deal.status == "fell_through":
        early = deal.notice_date is not None and e.date < deal.notice_date
    else:
        early = True
    if not early or _directed_by(deal, e.date):
        return None
    if e.kind == "closing":
        closing = _scheduled_closing(deal)
        if closing is None:
            return Item(
                "todo",
                f"{paid} for the closing. Enter the expected closing date: money may "
                "go to the closing agent up to 2 business days before it.",
                "1450.750(g)(5)",
            )
        first = ctx.days.before(closing, 2)
        if e.date >= first:
            return None
        return Item(
            "past",
            f"{paid}. It could go to the closing agent from {day_text(first)}, 2 "
            "business days before the scheduled closing.",
            "1450.750(g)(5)",
        )
    return Item(
        "past",
        f"{paid}, before the deal closed or ended. Under Escrow Record, enter the "
        "written direction, the contract terms or the court order it was paid under.",
        "1450.750(f), (g)",
    )


UNTIL = (
    "until all parties or their duly authorized agents have given a written "
    "release; or a civil action is filed by the brokerage or one of the parties, "
    "when the money may be deposited with the court; or the money is turned over "
    "to the State Treasurer or another appropriate State agency because the "
    "account is inactive, the parties can't be found or they can't reach a "
    "resolution"
)


def _dispute(deal: BrokerageDeal, held: Decimal, last: Optional[date], ctx: Context):
    """(h)(1): the deposit is held until one of three things happens."""
    since = (
        f"This deal's money has been in dispute since {day_text(deal.disputed_date)}"
    )
    if deal.dispute_outcome is None:
        if not held:
            return Item(
                "note", f"{since}. None of it is held in trust.", "1450.750(h)(1)"
            )
        return Item("hold", f"{since}. Hold the {usd(held)} {UNTIL}.", "1450.750(h)(1)")
    on = deal.dispute_outcome_date
    if deal.dispute_outcome == "release":
        # (h)(1)(A): no later than the next business day after the last
        # required written release is received
        done = None if held else last
        if not held and (last is None or last < on):
            return None
        return _dated(
            ctx,
            on,
            f"Paying out the money as the written release received on {day_text(on)} "
            "directs",
            "1450.750(h)(1)(A)",
            done,
        )
    if deal.dispute_outcome == "court":
        return Item(
            "note",
            f"A civil action over this deal's money was filed on {day_text(on)}. The "
            "money may be deposited with the court.",
            "1450.750(h)(1)(B)",
        )
    return Item(
        "note",
        f"The dispute ended on {day_text(on)}, with the money turned over to the "
        "State.",
        "1450.750(h)(1)(C)",
    )


def _paying_out(deal: BrokerageDeal, held: Decimal, last: Optional[date], ctx: Context):
    """(g)(1), (6) and (8): when what is held for others is to be paid out.
    ``held`` leaves out the brokerage's own commission, which is (g)(2)."""
    ended = deal.status in ("closed", "fell_through")
    kind, on, who = deal.direction_kind, deal.direction_date, deal.direction_note
    closed = _closed_on(deal)
    if kind == "court" and on:
        # (g)(8): according to the terms of the order, whatever else applies
        yield Item(
            "todo" if held else "note",
            f"A court order of {day_text(on)} ({who}) provides for this money. Pay it "
            "out according to its terms.",
            "1450.750(g)(8)",
        )
        return
    if kind == "written" and on:
        if not ended or on < (closed or deal.notice_date or on):
            # (g)(6): received before the closing or the end, the money goes
            # out by the business day after the last required direction
            after = last if last and last >= on else None
            if held or after:
                yield _dated(
                    ctx,
                    on,
                    f"Paying out the money as the written direction from {who} says, "
                    f"the last of it received on {day_text(on)},",
                    "1450.750(g)(6)",
                    after,
                )
        else:
            # (g)(1)(B): or otherwise as all principals direct in writing
            yield Item(
                "note",
                f"This money is paid out under the written direction of {who}, dated "
                f"{day_text(on)}.",
                "1450.750(g)(1)(B)",
            )
        return
    if not ended:
        return
    ending = "closed" if deal.status == "closed" else "ended"
    if deal.notice_date is None:
        # notice comes no sooner than the closing, so what was paid by the
        # next business day after that was in time
        in_time = (
            closed is not None
            and last is not None
            and last <= ctx.days.next_after(closed)
        )
        if held or (closed and last and not in_time):
            yield Item(
                "todo",
                f"Under Escrow Record, enter the day the brokerage had notice that "
                f"this deal {ending}. The money is to be paid out by the next "
                "business day after it.",
                "1450.750(g)(1)(A)",
            )
        return
    if deal.notice_date < EFFECTIVE or not (held or last):
        return
    # (g)(1)(A): the next business day after notice of the closing or the end
    if held or last > deal.notice_date:
        yield _dated(
            ctx,
            deal.notice_date,
            f"Paying out the {usd(held)} held" if held else "Paying out the money held",
            "1450.750(g)(1)(A)",
            None if held else last,
        )


def _commission(deal: BrokerageDeal, due: Decimal, ctx: Context):
    """(g)(2): no earlier than the day the deal closed and no later than the
    next business day, or as all principals direct in writing."""
    cite = "1450.750(g)(2)"
    if deal.status != "closed" or deal.closed_date < EFFECTIVE:
        return
    if deal.direction_kind in ("written", "court"):
        return
    moved = [e.date for e in trust.standing(deal) if e.kind == "commission"]
    early = [d for d in moved if d < deal.closed_date]
    if early:
        yield Item(
            "past",
            f"Commission was moved out of trust on {day_text(min(early))}, before the "
            f"deal closed on {day_text(deal.closed_date)}.",
            cite,
        )
    if due:
        yield _dated(
            ctx,
            deal.closed_date,
            f"Moving the {usd(due)} commission out of trust",
            cite,
        )
    elif moved:
        yield _dated(
            ctx,
            deal.closed_date,
            "Moving the commission out of trust",
            cite,
            max(moved),
        )


def deal_items(deal: BrokerageDeal, ctx: Context) -> list[Item]:
    entries = trust.standing(deal)
    if not entries:
        return []
    out = []
    if not (deal.seller_names and deal.buyer_names):
        lease = deal.deal_type == "lease"
        # (i)(2): the ledger names all parties to the transaction
        out.append(
            Item(
                "todo",
                "Under Escrow Record, enter the names of the "
                f"{'landlord and the tenant' if lease else 'seller and the buyer'}: "
                "the deal's ledger names all parties.",
                "1450.750(i)(2)",
            )
        )
    recent = [e for e in entries if e.date >= EFFECTIVE]
    for e in recent:
        if e.kind == "receipt":
            out += [_deposit(deal, e, ctx), _cash(e)]
        elif e.kind != "commission":
            out.append(_payment(deal, e, ctx))
    balance = trust.balance(deal)
    paid = [e.date for e in recent if e.kind not in ("receipt", "commission")]
    last = max(paid) if paid else None
    if deal.disputed_date:
        # a dispute sets aside the due dates below: the money stays put
        out.append(_dispute(deal, balance, last, ctx))
    else:
        commission = min(trust.commission_due(deal), balance)
        out += _paying_out(deal, balance - commission, last, ctx)
        out += _commission(deal, commission, ctx)
    return [i for i in out if i is not None]


def pay_notes(deal: BrokerageDeal, ctx: Context) -> list[str]:
    """What the Pay Out form says before anything is entered on it."""
    if _disputed_on(deal, ctx.today):
        return [
            f"This money is in dispute. The rule asks the brokerage to hold it {UNTIL}. "
            "(1450.750(h)(1))"
        ]
    if deal.status != "pending" or _directed_by(deal, ctx.today):
        return []
    closing = _scheduled_closing(deal)
    agent = (
        f"to the closing agent from {day_text(ctx.days.before(closing, 2))}"
        if closing
        else "to the closing agent up to 2 business days before the closing"
    )
    return [
        "This deal has not closed or ended. Until it does, the money stays in the "
        "account unless it is paid out on the written direction of all principals, "
        f"as the signed contract provides, on a court order, or {agent}. Enter which "
        "under Escrow Record. (1450.750(f), (g))"
    ]


# ---------------------------------------------------------------------------
# A trust account
# ---------------------------------------------------------------------------


def _month_end(day: date) -> date:
    return (day.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def _kept_until(end: date) -> date:
    # (i)(3): at least 5 years from the last day of the month covered
    try:
        return end.replace(year=end.year + 5)
    except ValueError:  # February 29
        return date(end.year + 5, 3, 1)


def months(db: Session, row: TrustAccount, ctx: Context) -> list[dict]:
    """Each full month since the account's first entry, newest first: whether
    anything happened in it, its statement, and the reconciliation due 10
    days after the statement was received, (i)(3)."""
    active: set[date] = set()
    for model in (TrustEntry, TrustOwnEntry):
        for e in db.query(model).filter_by(account_id=row.account_id, voided=False):
            active.add(_month_end(e.date))
            # money taken in one month and deposited in the next
            if getattr(e, "deposited_date", None):
                active.add(_month_end(e.deposited_date))
    statements = {
        _month_end(s.statement_date): s
        for s in db.query(TrustStatement)
        .filter_by(account_id=row.account_id)
        .order_by(TrustStatement.statement_date)
    }
    completed: dict[date, date] = {}
    for r in (
        db.query(Reconciliation)
        .filter_by(account_id=row.account_id, status=ReconciliationStatus.COMPLETED)
        .order_by(Reconciliation.id.desc())
    ):
        if r.completed_at:
            # stored in UTC; the first time it was finished is what counts
            done = r.completed_at.replace(tzinfo=timezone.utc).astimezone().date()
            completed[_month_end(r.statement_date)] = done
    if not (active or statements):
        return []
    end = max(_month_end(min([*active, *statements])), _month_end(EFFECTIVE))
    out = []
    while end < ctx.today or end in statements:
        s = statements.get(end)
        reconciled = (s and s.reconciled_date) or completed.get(end)
        out.append(
            {
                "month": end,
                "activity": end in active,
                "statement_id": s.id if s else None,
                "statement_date": s.statement_date if s else None,
                "received_date": s.received_date if s else None,
                # (i)(3): within 10 days after receipt, except a month with
                # no activity
                "due": (
                    s.received_date + timedelta(days=10)
                    if s and end in active
                    else None
                ),
                "reconciled_date": reconciled,
                # the one typed here, when it was not finished under Banking
                "entered_reconciled_date": s.reconciled_date if s else None,
                "keep_until": _kept_until(end),
            }
        )
        end = _month_end(end + timedelta(days=1))
    return out[::-1]


def _month_item(m: dict, name: str, ctx: Context) -> Optional[Item]:
    cite = "1450.750(i)(3)"
    month = f"{m['month']:%B %Y}"
    if not m["activity"]:
        return None
    if m["received_date"] is None:
        return Item(
            "todo",
            f"Enter the day the {month} bank statement of {name} was received. It is "
            "to be reconciled within 10 days after that.",
            cite,
        )
    due, done = m["due"], m["reconciled_date"]
    what = f"Reconciling the {month} statement of {name}"
    if done is None:
        late = ctx.today > due
        return Item(
            "late" if late else "due",
            f"{what} {'was' if late else 'is'} due by {day_text(due)}.",
            cite,
            due,
        )
    if done > due:
        return Item(
            "past",
            f"{what} was due by {day_text(due)} and was done on {day_text(done)}.",
            cite,
            due,
        )
    return None


def _listed(words: list[str]) -> str:
    if len(words) < 3:
        return " and ".join(words)
    return f"{', '.join(words[:-1])} and {words[-1]}"


def account_items(db: Session, row: TrustAccount, ctx: Context) -> list[Item]:
    out = []
    name = row.account.name
    bank = describe(db, row.account_id)
    missing = [
        words
        for words, there in (
            ("the bank's name", bank["bank_name"]),
            ("the bank's address", row.bank_address),
            ("the account number", bank["has_account_number"]),
        )
        if not there
    ]
    if missing:
        out.append(
            Item(
                "todo",
                f"Enter {_listed(missing)} for {name}: the Master Escrow Account "
                "Log lists every escrow account's number and its bank's name and "
                "address.",
                "1450.750(i)(5)",
            )
        )
    # (b)(5): no more of the broker's own than the depository's minimum to
    # charge nothing, with proof of it
    own = trust.own_balance(db, row.account_id)
    cite = "1450.750(b)(5)"
    if own > 0 and row.own_minimum is None:
        out.append(
            Item(
                "todo",
                f"The brokerage has {usd(own)} of its own in {name}. Enter the least "
                "the bank asks to be kept there to charge nothing.",
                cite,
            )
        )
    elif own > 0 and own > dec(row.own_minimum):
        over = own - dec(row.own_minimum)
        out.append(
            Item(
                "todo",
                f"The brokerage has {usd(own)} of its own in {name}, {usd(over)} more "
                f"than the {usd(row.own_minimum)} the bank asks for to charge nothing.",
                cite,
            )
        )
    if own > 0 and row.own_minimum is not None and not row.own_minimum_proof:
        out.append(
            Item(
                "todo",
                f"Enter where the proof of the bank's minimum for {name} is kept.",
                cite,
            )
        )
    out += [_month_item(m, name, ctx) for m in months(db, row, ctx)[::-1]]
    return [i for i in out if i is not None]


# ---------------------------------------------------------------------------
# What it says to keep that a program can't keep, and the rule itself
# ---------------------------------------------------------------------------

CHECKLIST = (
    (
        "A copy of every check, cashier's check, certified check, money order, "
        "promissory note or other instrument received as escrow money.",
        "1450.750(i)(8)",
    ),
    (
        "A copy or other documentation of all funds paid from, or transferred in or "
        "out of, an escrow account.",
        "1450.750(i)(8)",
    ),
    (
        "The bank's deposit slips, disbursement slips and other bank receipts, or "
        "electronic records, that account for what is on the ledgers. The journal "
        "and the ledgers here come from the same entries.",
        "1450.750(i)(2)",
    ),
    ("The monthly bank statements.", "1450.755(a)(1)(B)"),
    ("A copy of the receipt given for any cash.", "1450.750(c)"),
    (
        "Proof that the brokerage's own funds in an account are no more than the "
        "bank's minimum to charge nothing.",
        "1450.750(b)(5)",
    ),
    (
        "When escrow money is moved to another account to be paid out, all records "
        "of the payment from that other account.",
        "1450.750(i)(4)",
    ),
    (
        "All of these escrow records for 5 years, those of the last 2 years in the "
        "brokerage's office or place of business.",
        "1450.755(a)(2)",
    ),
    ("The records of each transaction for 5 years.", "1450.755(a)(3)(C)"),
    (
        "A backup of records kept electronically, made at least once a month.",
        "1450.755(b)",
    ),
    (
        "Escrow records ready for the Division within 24 hours after it asks.",
        "1450.750(i)(7)",
    ),
    (
        "Written notice to all principals when one fails to tender escrow money, a "
        "payment of it is dishonored, or the amount appears deficient under the "
        "signed contract.",
        "1450.750(e)",
    ),
    (
        "Updated information to the Division within 10 days after a change of "
        "depository, method of doing business or who may withdraw.",
        "1450.750(m)(2)",
    ),
    (
        "If escrow records are lost, stolen or destroyed: a report to the "
        "Division's enforcement division within 48 hours, and copies obtained at "
        "once to rebuild them.",
        "1450.750(i)(9), 1450.755(d)",
    ),
)


def _worksheet(db: Session, ask) -> dict:
    return records.reconciliation(db, ask, months)


RULE = StateRule(
    code="IL",
    name="Illinois",
    citation="68 Ill. Adm. Code 1450.750",
    effective=EFFECTIVE,
    responsible=(
        "This page lists dates and records from that rule; the sponsoring broker "
        "remains responsible for the escrow account (1450.750(i)(10))."
    ),
    records=(
        Record(
            "journal",
            "Escrow Journal",
            "1450.750(i)(1)",
            ("account", "period"),
            records.journal,
        ),
        Record(
            "ledgers",
            "Escrow Ledgers",
            "1450.750(i)(2)",
            ("account", "period"),
            records.ledgers,
        ),
        Record(
            "reconciliation",
            "Monthly Reconciliation Statement",
            "1450.750(i)(3)",
            ("account", "as_of"),
            _worksheet,
        ),
        Record(
            "log",
            "Master Escrow Account Log",
            "1450.750(i)(5)",
            ("numbers",),
            records.account_log,
        ),
    ),
    checklist=CHECKLIST,
    # (b)(5): "specifically documented as being for service charges"
    own_purpose=" for service charges",
    own_note=(
        "Keep only enough of the brokerage's own money here to avoid the bank's "
        "service charges, with proof that it is no more than the bank's minimum. "
        "(1450.750(b)(5))"
    ),
    deal_items=deal_items,
    pay_notes=pay_notes,
    account_items=account_items,
    months=months,
)
