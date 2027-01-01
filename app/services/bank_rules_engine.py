# ============================================================================
# Bank rule application — shared by every bank-feed importer (OFX, CSV,
# SimpleFIN) and the Bank Rules page.
#
# A rule SUGGESTS a category for a statement line that matches its payee
# pattern. It never changes the line's status and never posts: adding to
# the books is one explicit click ("Add" / "Add all categorised"), so
# nothing reaches the ledger silently (issue #114).
# ============================================================================

import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Mapping, Optional

from sqlalchemy.orm import Session

from app.models.banking import BankTransaction
from app.services.accounting import _q

logger = logging.getLogger(__name__)


def payout_suggestion(
    db: Session,
    settings: Mapping[str, str],
    payee: Optional[str],
    line: Optional[BankTransaction] = None,
) -> Optional[dict]:
    """A deposit whose payee names Stripe, PayPal or Square (whole word,
    case-insensitive), on a company with that provider's clearing on, can
    be recorded as a payout of that provider (#584).

    Advisory only and a pure read: it creates no account, commits nothing,
    and posts nothing. Returns the provider, its display name and the
    clearing balance (shown as information; the modal pre-fills the gross
    with the deposit's net), or None.

    Clearing turned off still offers it while the clearing account holds a
    balance. When `line` is given and a ledger entry already matches it (a
    payout recorded by hand, whose feed line arrived late), nothing is
    suggested: that deposit wants Match, not a second posting. The
    caller gates on a deposit (amount > 0) and an unmatched line; this only
    decides provider and reads the clearing balance.

    No clearing account yet means nothing has cleared, so there is nothing
    to pay out and the suggestion is None — the chart is left untouched by
    merely listing the review queue."""
    from datetime import date as _date

    from app.services.bank_register import balance_as_of
    from app.services.payments.clearing import (
        DISPLAY_NAMES,
        PROVIDER_NAMES,
        clearing_enabled,
        existing_clearing_account,
    )

    text = (payee or "").lower()
    for provider in PROVIDER_NAMES:
        if not re.search(rf"\b{re.escape(provider)}\b", text):
            continue
        acct = existing_clearing_account(db, provider)
        if acct is None:
            return None
        balance, _ = balance_as_of(db, acct, _date.today())
        if not clearing_enabled(settings, provider) and balance <= 0:
            continue
        if line is not None and _has_ledger_match(db, line):
            return None
        return {
            "provider": provider,
            "display_name": DISPLAY_NAMES[provider],
            "clearing_balance": balance,
        }
    return None


def _has_ledger_match(db: Session, line: BankTransaction) -> bool:
    """An unlinked ledger entry on the feed's account already has this
    line's amount near its date, so the line is a Match, not a new posting."""
    from app.services import bank_matching as m

    return bool(
        m.candidate_lines(db, m._feed_account(db, line).id, line.amount, line.date)
    )


# A rule's payee pattern (#1064, NEW-259): `*` stands for any run of
# characters, as people type it ("T-MOBILE*"), and `\*` is a star itself,
# the one banks print ("SQ \*JOES"); `\\` is a backslash before a star.
# Every other character, a backslash before anything else included, is
# itself. A rule made before the wildcard had its stars escaped by the
# migration (c1064a5e7b2d), so it files exactly what it filed before.
def pattern_parts(pattern: str | None) -> list[str | None]:
    """The pattern as text runs and wildcards (None), in order."""
    parts: list[str | None] = []
    text: list[str] = []
    chars = (pattern or "").strip()
    i = 0
    while i < len(chars):
        c = chars[i]
        if c == "\\" and i + 1 < len(chars) and chars[i + 1] in "*\\":
            text.append(chars[i + 1])
            i += 2
            continue
        if c == "*":
            if text:
                parts.append("".join(text))
                text = []
            if not parts or parts[-1] is not None:
                parts.append(None)
        else:
            text.append(c)
        i += 1
    if text:
        parts.append("".join(text))
    return parts


def escape_pattern(text: str | None) -> str:
    """A pattern that matches `text` as it is written, every star in it a
    star itself: what a pattern made from a payee or a vendor's name is."""
    text = text or ""
    out = []
    for i, c in enumerate(text):
        if c == "*":
            out.append("\\*")
        elif c == "\\" and i + 1 < len(text) and text[i + 1] in "*\\":
            out.append("\\\\")
        else:
            out.append(c)
    return "".join(out)


PATTERN_EMPTY = (
    "A payee pattern needs some of the text the bank prints; a pattern of "
    "only * or spaces would match nothing. To match a star the bank prints, "
    "type \\*."
)


def pattern_problem(pattern: str | None) -> str | None:
    """The sentence when a pattern has no text to match, else None."""
    if any(p is not None and p.strip() for p in pattern_parts(pattern)):
        return None
    return PATTERN_EMPTY


def _between_stars(parts: list) -> list[str]:
    """The pattern's text as the pieces its stars separate: "a*b" is a and
    b, and a star at either end leaves an empty piece there."""
    pieces, piece = [], ""
    for part in parts:
        if part is None:
            pieces.append(piece)
            piece = ""
        else:
            piece += part
    pieces.append(piece)
    return pieces


def _in_order(pieces: list[str], payee: str, open_start: bool, open_end: bool) -> bool:
    """Whether the pieces are in `payee` in order, each after the one
    before. The first starts the payee unless `open_start`, and the last
    ends it unless `open_end`. Each piece is looked for once, at the first
    place it fits, so the time it takes grows with the payee's length and
    not with the number of stars (a pattern is not made into a regular
    expression, which could take minutes on a pattern of many stars)."""
    at, last = 0, len(pieces) - 1
    for i, piece in enumerate(pieces):
        if i == last and not open_end:
            if i == 0 and not open_start:
                return payee == piece
            return len(payee) - len(piece) >= at and payee.endswith(piece)
        if i == 0 and not open_start:
            if not payee.startswith(piece):
                return False
            at = len(piece)
            continue
        found = payee.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    return True


def _matches(rule_type: str, pattern: str, payee: str, literal: bool = False) -> bool:
    """`payee` is lower-cased. A `*` in the pattern stands for any run of
    characters and `\\*` is a star itself (pattern_parts). `literal` reads
    the whole pattern as plain text: a vendor's own name, whose star is the
    one in the name."""
    if literal:
        pattern = escape_pattern((pattern or "").strip())
    if pattern_problem(pattern):
        return False
    parts = [p if p is None else p.lower() for p in pattern_parts(pattern)]
    if None in parts:
        if rule_type not in ("exact", "starts_with", "contains"):
            return False
        return _in_order(
            _between_stars(parts),
            payee,
            open_start=rule_type == "contains",
            open_end=rule_type != "exact",
        )
    text = "".join(parts)
    if rule_type == "contains":
        return text in payee
    if rule_type == "starts_with":
        return payee.startswith(text)
    if rule_type == "exact":
        return payee == text
    return False


# An amount on a rule (#1351). A rule matched on text alone files every
# line from the same merchant one way, and one merchant often bills two
# things (a monthly plan and one-off purchases). A rule may also ask for an
# amount: amount_min and amount_max, the smallest and the largest, each
# included and either one left out for no bound (the same figure in both is
# that amount exactly), compared without the sign to the cent; and
# amount_direction, "out" for money out only (a negative statement amount)
# or "in" for money in only. A rule with an amount matches only when its
# pattern and its amount both do; the order rules are tried in is unchanged
# (priority, then the older rule), so a rule with an amount for a merchant
# goes at or above the merchant's rule without one. A line with no amount
# matches no rule that asks for one: it comes in uncategorized rather than
# misfiled.
def has_amount(rule) -> bool:
    """Whether the rule asks for an amount or a direction."""
    return any(
        getattr(rule, key, None) is not None
        for key in ("amount_min", "amount_max", "amount_direction")
    )


def _amount_ok(rule, amount) -> bool:
    """True when the rule asks for no amount, or `amount` (the statement
    line's signed amount) is one it asks for."""
    if not has_amount(rule):
        return True
    if amount is None:
        return False
    try:
        signed = Decimal(str(amount))
    except InvalidOperation:
        return False
    if not signed.is_finite():
        return False
    direction = rule.amount_direction
    if direction == "out" and not signed < 0:
        return False
    if direction == "in" and not signed > 0:
        return False
    a = _q(abs(signed))
    if rule.amount_min is not None and a < _q(rule.amount_min):
        return False
    if rule.amount_max is not None and a > _q(rule.amount_max):
        return False
    return True


# A rule's second pattern, on the description (the text the bank prints
# beside the payee: a meter number, a service address, a reference). How it
# joins the payee pattern: "none" (every rule before the description pattern
# was added: the payee alone), "and" (both must match) or "or" (either may).
# A blank side has no say: with "and" or "or" and no payee pattern, the
# description alone decides.
DESCRIPTION_JOINS = ("none", "and", "or")

DESCRIPTION_EMPTY = (
    "A description pattern needs some of the text the bank prints; a pattern "
    "of only * or spaces would match nothing. To match a star the bank "
    "prints, type \\*."
)


def rule_problem(
    pattern: str | None, join: str | None, description_pattern: str | None
) -> str | None:
    """The sentence when a rule's patterns can match nothing, else None.
    Payee only: its payee pattern needs text. With the description: the
    description pattern needs text, and a payee pattern, which may then be
    left blank, needs text when one is given."""
    if (join or "none") == "none":
        return pattern_problem(pattern)
    if pattern_problem(description_pattern):
        return DESCRIPTION_EMPTY
    if (pattern or "").strip():
        return pattern_problem(pattern)
    return None


def _payee_hit(rule, payee: str, vendor_names: dict | None) -> bool | None:
    """The payee pattern matches the payee (lower-cased) — or, for a rule
    that names a vendor (#493), the vendor's own name does, the same way: a
    vendor renamed after its rule was made is still found. None when the
    pattern is blank (it then has no say)."""
    if not (rule.pattern or "").strip():
        return None
    if _matches(rule.rule_type, rule.pattern, payee):
        return True
    if rule.vendor_id and vendor_names:
        name = vendor_names.get(rule.vendor_id)
        return _matches(rule.rule_type, name, payee, literal=True)
    return False


def _hit(
    rule,
    payee: str,
    vendor_names: dict | None = None,
    amount=None,
    description: str = "",
) -> bool:
    """The rule matches a line of this payee and description (both
    lower-cased): by its payee pattern alone, or joined to its description
    pattern by AND or OR (DESCRIPTION_JOINS). A rule that asks for an amount
    also needs the line's `amount` to be one it asks for, whichever patterns
    match."""
    if not _amount_ok(rule, amount):
        return False
    join = getattr(rule, "description_join", None) or "none"
    by_payee = _payee_hit(rule, payee, vendor_names)
    if join not in ("and", "or"):
        return by_payee is True
    dpat = getattr(rule, "description_pattern", None)
    by_desc = (
        _matches(rule.description_rule_type or "contains", dpat, description)
        if (dpat or "").strip()
        else None
    )
    said = [x for x in (by_payee, by_desc) if x is not None]
    if not said:
        return False
    return all(said) if join == "and" else any(said)


def _active_rules(db: Session):
    from app.models.bank_rules import BankRule

    return (
        db.query(BankRule)
        .filter(BankRule.is_active)
        .order_by(BankRule.priority.desc(), BankRule.id)
        .all()
    )


def _vendor_names(db: Session, rules) -> dict:
    from app.models.contacts import Vendor

    ids = {r.vendor_id for r in rules if r.vendor_id}
    if not ids:
        return {}
    return {v.id: v.name for v in db.query(Vendor).filter(Vendor.id.in_(ids))}


def rule_for(
    db: Session, payee: str | None, amount=None, description: str | None = None
):
    """The active rule a statement line with this payee (and signed amount,
    and description)
    follows (highest priority first, first hit wins), or None."""
    rules = _active_rules(db)
    names = _vendor_names(db, rules)
    text = (payee or "").lower()
    desc = (description or "").lower()
    return next((r for r in rules if _hit(r, text, names, amount, desc)), None)


def rule_dimensions(
    db: Session,
    payee: str | None,
    amount=None,
    description: str | None = None,
) -> tuple[int | None, int | None]:
    """(class id, job id) the rule a statement line with this payee follows
    names (#675), each None when it names none or when the class has since
    been archived or the job made inactive (the line then comes in without
    it, as a line no rule names does). Like the vendor, they are not kept on
    the statement line: Add asks the rule (bank_matching.add)."""
    rule = rule_for(db, payee, amount, description)
    if rule is None:
        return None, None
    from app.models.classes import TxnClass
    from app.models.jobs import Job

    class_id = job_id = None
    if rule.class_id:
        cls = db.get(TxnClass, rule.class_id)
        if cls is not None and not cls.is_archived:
            class_id = cls.id
    if rule.job_id:
        job = db.get(Job, rule.job_id)
        if job is not None and job.is_active is not False:
            job_id = job.id
    return class_id, job_id


def rule_costs(db: Session, rule, job_id) -> tuple[int | None, str | None]:
    """(cost code id, cost type) `rule` gives a line it puts on its job
    (#1501): only when `job_id`, the job the line is added on, is the
    rule's own, so a job picked on the row instead takes none of them (the
    row's pick wins, as it does for the job). A code since deleted, or a
    type the company no longer has, is passed over, as a rule's inactive
    job is. A blank type is the code's own (job_line_costs)."""
    if rule is None or not rule.job_id or job_id is None or rule.job_id != job_id:
        return None, None
    from app.models.cost_codes import CostCode
    from app.services.job_costing import read_cost_type_map

    code = rule.cost_code_id
    if code is not None and db.get(CostCode, code) is None:
        code = None
    kind = rule.cost_type
    if kind is not None and kind not in read_cost_type_map(db):
        kind = None
    return code, kind


def rule_customer(db: Session, rule, amount):
    """The customer `rule` gives a statement line of `amount` (#1075): the
    rule's customer on money in, None on money out (the rule's vendor is
    its name there) and None when the customer is gone or inactive (the
    line then comes in without it, as a line whose rule names none)."""
    if rule is None or not rule.customer_id or not amount or amount <= 0:
        return None
    from app.models.contacts import Customer

    customer = db.get(Customer, rule.customer_id)
    if customer is None or customer.is_active is False:
        return None
    return customer


def rule_memo(rule) -> str | None:
    """The memo `rule` gives a line it matches (#1075), or None."""
    return ((rule.memo or "").strip() or None) if rule is not None else None


def rule_picks(db: Session, rows) -> dict[int, dict]:
    """What the rule each unmatched statement line follows gives it besides
    the category, by line id: {"class_id", "job_id", "vendor_id",
    "vendor_name", "customer_id", "customer_name", "memo", "cost_code_id",
    "cost_type"}, each None when
    the rule names none (or the class is archived, the job inactive). The
    customer is given to money in, and there the rule's vendor only when it
    names no customer (rule_customer, #1075). The review row is drawn with them, so it
    shows the class and the vendor Add will post with (rule_dimensions and
    _entry_vendor in bank_matching ask the same rule)."""
    rows = [r for r in rows if r.match_status == "unmatched"]
    if not rows:
        return {}
    rules = _active_rules(db)
    if not rules:
        return {}
    from app.models.classes import TxnClass
    from app.models.contacts import Vendor
    from app.models.jobs import Job

    names = _vendor_names(db, rules)
    out = {}
    for line in rows:
        text = (line.payee or "").lower()
        desc = (line.description or "").lower()
        rule = next((r for r in rules if _hit(r, text, names, line.amount, desc)), None)
        if rule is None:
            continue
        cls = db.get(TxnClass, rule.class_id) if rule.class_id else None
        job = db.get(Job, rule.job_id) if rule.job_id else None
        customer = rule_customer(db, rule, line.amount)
        vendor = (
            db.get(Vendor, rule.vendor_id)
            if rule.vendor_id and customer is None
            else None
        )
        job_id = job.id if job is not None and job.is_active is not False else None
        # where on its job the cost belongs (#1501), with the job alone
        code, kind = rule_costs(db, rule, job_id)
        out[line.id] = {
            "class_id": cls.id if cls is not None and not cls.is_archived else None,
            "job_id": job_id,
            "cost_code_id": code,
            "cost_type": kind,
            "vendor_id": vendor.id if vendor is not None else None,
            "vendor_name": vendor.name if vendor is not None else None,
            "customer_id": customer.id if customer is not None else None,
            "customer_name": customer.name if customer is not None else None,
            "memo": rule_memo(rule),
        }
    return out


# A statement line's category and the rule that set it (#1578). A rule that
# sets a line's category names itself on the line (category_rule_id); a
# category picked by hand names no rule. A run of the rules fills a line
# with no category and keeps a category a rule set in step with the rules
# as they are now: the rule the line follows now sets its category, and a
# line no rule gives a category any more loses the one a rule set. It never
# replaces a category picked by hand (set, with no rule named). Lines
# already in the books, or excluded, are not touched.


def _waiting_lines(db: Session, bank_account_id: int | None = None):
    """The To Review lines a run may change: no category, or one a rule
    set."""
    from sqlalchemy import or_

    q = db.query(BankTransaction).filter(
        BankTransaction.match_status == "unmatched",
        or_(
            BankTransaction.category_account_id.is_(None),
            BankTransaction.category_rule_id.isnot(None),
        ),
    )
    if bank_account_id:
        q = q.filter(BankTransaction.bank_account_id == bank_account_id)
    return q.order_by(BankTransaction.id).all()


def _follows(rules, names, line):
    """The rule `line` follows (first hit, highest priority first), or
    None."""
    payee = (line.payee or "").lower()
    desc = (line.description or "").lower()
    return next((r for r in rules if _hit(r, payee, names, line.amount, desc)), None)


def settle_line(line: BankTransaction, rule) -> bool:
    """Bring `line`'s category in step with `rule`, the rule it follows now
    (None for none). A category picked by hand stays. Returns True when the
    category changed (a new rule naming the same account is no change)."""
    if line.category_account_id is not None and line.category_rule_id is None:
        return False
    if rule is not None and rule.account_id:
        account_id, rule_id = rule.account_id, rule.id
    else:
        account_id = rule_id = None
    changed = line.category_account_id != account_id
    line.category_account_id = account_id
    line.category_rule_id = rule_id
    return changed


def _run(db: Session, lines, rules, names) -> int:
    return sum(_run_by_account(db, lines, rules, names).values())


def _run_by_account(db: Session, lines, rules, names) -> dict[int, int]:
    """{bank account id: lines whose category changed}, each account
    that had a change."""
    changed: dict[int, int] = {}
    for line in lines:
        if settle_line(line, _follows(rules, names, line)):
            changed[line.bank_account_id] = changed.get(line.bank_account_id, 0) + 1
    return changed


def apply_bank_rules_report(
    db: Session, bank_account_id: int | None = None
) -> tuple[dict[int, int], dict[str, int]]:
    """apply_bank_rules_by_account, with what the rules found, so a run that
    changed nothing can say why. One pass over every To Review line of the
    account (or of all of them). The second value counts:

    - ``active_rules``: the rules that ran;
    - ``rules_matched``: the lines some rule matches;
    - ``already_set``: of those, the lines that had the rule's category
      before the run;
    - ``kept_by_hand``: of those, the lines left alone because their
      category was picked by hand;
    - ``without_category``: of those, the lines whose rule names no
      category, so it gives them none.

    Commits."""
    rules = _active_rules(db)
    names = _vendor_names(db, rules)
    q = db.query(BankTransaction).filter(BankTransaction.match_status == "unmatched")
    if bank_account_id:
        q = q.filter(BankTransaction.bank_account_id == bank_account_id)
    changed: dict[int, int] = {}
    found = {
        "active_rules": len(rules),
        "rules_matched": 0,
        "already_set": 0,
        "kept_by_hand": 0,
        "without_category": 0,
    }
    for line in q.order_by(BankTransaction.id).all():
        rule = _follows(rules, names, line)
        by_hand = line.category_account_id is not None and line.category_rule_id is None
        if rule is not None:
            found["rules_matched"] += 1
        if by_hand:
            # never replaced, and so never one of _waiting_lines
            if rule is not None:
                found["kept_by_hand"] += 1
            continue
        if settle_line(line, rule):
            changed[line.bank_account_id] = changed.get(line.bank_account_id, 0) + 1
        elif rule is not None:
            found["already_set" if rule.account_id else "without_category"] += 1
    db.commit()
    return changed, found


def apply_bank_rules_by_account(
    db: Session, bank_account_id: int | None = None
) -> dict[int, int]:
    """Run the active rules over the To Review lines of one bank or card
    account, or of all of them (#1577): a line with no category is filled,
    a category a rule set follows the rules as they are now, a category
    picked by hand stays. Returns {bank account id: lines whose category
    changed}. Commits."""
    return apply_bank_rules_report(db, bank_account_id)[0]


def apply_bank_rules(db: Session, bank_account_id: int | None = None) -> int:
    """apply_bank_rules_by_account, counted: how many lines' category
    changed. The vendor, class and job a rule names are not kept on the
    line: Add asks the same rule again (bank_matching.add,
    rule_dimensions)."""
    return sum(apply_bank_rules_by_account(db, bank_account_id).values())


def rerun_rule(db: Session, rule) -> int:
    """After `rule` is edited (or turned off): the To Review lines it set,
    and the ones it now matches that have no category or one a rule set,
    are brought in step with the rules as they are now. Lines it set but no
    longer matches lose the category (or take another rule's); an inactive
    rule matches nothing. Every account's lines, since a rule names no
    account. Returns how many lines' category changed; does not commit."""
    rules = _active_rules(db)
    names = _vendor_names(db, rules + [rule])
    hits = []
    for line in _waiting_lines(db):
        if line.category_rule_id == rule.id or (
            rule.is_active and _follows([rule], names, line) is not None
        ):
            hits.append(line)
    return _run(db, hits, rules, names)


def release_rule(db: Session, rule) -> int:
    """Before `rule` is deleted: the lines it set no longer name it. Those
    not in the books lose the category it set, and the ones still in To
    Review take what the other active rules give them; a line already in
    the books keeps its category. Returns how many To Review lines'
    category changed; does not commit."""
    lines = (
        db.query(BankTransaction)
        .filter(BankTransaction.category_rule_id == rule.id)
        .order_by(BankTransaction.id)
        .all()
    )
    rules = [r for r in _active_rules(db) if r.id != rule.id]
    names = _vendor_names(db, rules)
    changed = 0
    for line in lines:
        in_books = line.transaction_line_id is not None or line.match_status in (
            "added",
            "auto",
            "manual",
        )
        if in_books:
            line.category_rule_id = None
            continue
        before = line.category_account_id
        line.category_account_id = line.category_rule_id = None
        if line.match_status == "unmatched":
            settle_line(line, _follows(rules, names, line))
            if line.category_account_id != before:
                changed += 1
    return changed
