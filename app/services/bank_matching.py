"""Statement lines (bank feeds, OFX/CSV imports) are a review queue: each
one is matched to a posting the ledger already has, or added as a new
posting, or excluded (issue #114). Nothing posts silently.

Sign contract (see bank_posting): a statement amount > 0 is a DEBIT to
the bank/card ledger account, < 0 a CREDIT, whatever the account type.
"""

from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import exists, func
from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.models.contacts import Customer, Vendor
from app.models.banking import BankAccount, BankTransaction
from app.models.transactions import Transaction, TransactionLine
from app.services.accounting import _q
from app.services.bank_posting import post_bank_entry
from app.services.bank_register import (
    document_name,
    document_names,
    payees_for,
    references_for,
    source_link,
    voided_transaction_ids,
)
from app.services.closing_date import check_closing_date
from app.services.entry_text import BANK_ENTRY_HEADER, header_text

AUTO_WINDOW_DAYS = 5
CANDIDATE_WINDOW_DAYS = 30
# the ranges Match offers (#1050): days either side of the line's date,
# "all" for any date
MATCH_RANGES = {"30": 30, "90": 90, "365": 365, "all": None}


def _feed_account(db: Session, bt: BankTransaction) -> Account:
    ba = bt.bank_account or db.query(BankAccount).get(bt.bank_account_id)
    if not ba or not ba.account_id:
        raise HTTPException(
            status_code=400, detail="Link this feed to a ledger account first"
        )
    acct = db.query(Account).filter(Account.id == ba.account_id).first()
    if not acct or not acct.bank_kind:
        raise HTTPException(
            status_code=400,
            detail="The feed's ledger account is not a bank or card account",
        )
    return acct


def candidate_lines(
    db: Session,
    account_id: int,
    amount: Decimal,
    on_date: date,
    window_days: int | None = CANDIDATE_WINDOW_DAYS,
    exclude_line_ids=frozenset(),
) -> list[dict]:
    """Unlinked, unreconciled ledger lines on `account_id` with exactly this
    amount on the statement's side, within the window (None: any date,
    #1050), nearest date first. Voided postings and their reversals never
    qualify."""
    amount = _q(amount)
    side = TransactionLine.debit if amount > 0 else TransactionLine.credit
    linked = exists().where(BankTransaction.transaction_line_id == TransactionLine.id)
    q = (
        db.query(TransactionLine, Transaction)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.account_id == account_id)
        .filter(side == abs(amount))
        .filter(TransactionLine.reconciliation_id.is_(None))
        .filter(~linked)
        .filter(~Transaction.source_type.like("%\\_void", escape="\\"))
    )
    # Keep the usual 30-day window for ordinary entries. Photographed
    # outgoing checks can clear much later; the native agent uses this
    # same candidate function and must be able to propose those matches.
    extended = amount < 0 and window_days == CANDIDATE_WINDOW_DAYS
    query_days = 90 if extended else window_days
    if query_days is not None:
        q = q.filter(
            Transaction.date >= on_date - timedelta(days=query_days),
            Transaction.date <= on_date + timedelta(days=query_days),
        )
    rows = [(tl, txn) for tl, txn in q.all() if tl.id not in exclude_line_ids]
    if not rows:
        return []
    voided = voided_transaction_ids(db, {txn.id for _, txn in rows})
    rows = [(tl, txn) for tl, txn in rows if txn.id not in voided]
    if extended:
        from app.services.check_evidence_matching import _photos

        rows = [
            (tl, txn)
            for tl, txn in rows
            if abs((txn.date - on_date).days) <= window_days
            or (0 <= (on_date - txn.date).days <= 90 and _photos(db, txn.id))
        ]
    payees = payees_for(db, [txn for _, txn in rows])
    refs = references_for(db, list({txn.id: txn for _, txn in rows}.values()))
    rows.sort(key=lambda r: (abs((r[1].date - on_date).days), r[1].id, r[0].id))
    names = document_names(db, (txn for _, txn in rows))
    return [
        {
            "line_id": tl.id,
            "transaction_id": txn.id,
            "date": txn.date.isoformat(),
            "days_off": abs((txn.date - on_date).days),
            "description": header_text(txn, tl.description),
            "payee": payees.get(txn.id, ""),
            "reference": refs.get(txn.id, ""),
            "source_type": txn.source_type,
            "source_kind": txn.source_kind,
            "doc_label": document_name(txn, names),
            "source_link": source_link(txn),
            "amount": float(amount),
            "cleared": bool(tl.cleared),
        }
        for tl, txn in rows
    ]


def _link(bt: BankTransaction, line: TransactionLine, status: str) -> None:
    bt.transaction_id = line.transaction_id
    bt.transaction_line_id = line.id
    bt.match_status = status
    line.cleared = True


def auto_match(db: Session, bank_account: BankAccount, rows) -> int:
    """Link each unmatched statement line to the one nearest ledger line
    with its amount within ±AUTO_WINDOW_DAYS. A check number narrows to
    lines carrying it as reference. Two candidates at the same distance is
    ambiguity, and ambiguity stays unmatched — no guessing."""
    if not bank_account.account_id:
        return 0
    consumed: set[int] = set()
    matched = 0
    from app.services.check_evidence_matching import auto_choice
    from app.services.audit import log_event

    for bt in sorted(rows, key=lambda r: (r.date, r.id)):
        if bt.match_status != "unmatched":
            continue
        photo_context, choice = auto_choice(db, bt, bank_account.account_id, consumed)
        if photo_context:
            if choice is None:
                continue  # a missing/conflicting/ambiguous reference needs review
            locked = (
                db.query(BankTransaction)
                .filter_by(id=bt.id)
                .with_for_update()
                .populate_existing()
                .first()
            )
            if (
                locked is None
                or locked.match_status != "unmatched"
                or locked.transaction_line_id
            ):
                continue
            bt = locked
            # The existing ledger line is locked and rechecked; no new posting.
            line = (
                db.query(TransactionLine)
                .filter_by(id=choice["line_id"])
                .with_for_update()
                .first()
            )
            if (
                line is None
                or line.reconciliation_id
                or db.query(BankTransaction.id)
                .filter_by(transaction_line_id=line.id)
                .first()
            ):
                continue
            _link(bt, line, "auto")
            consumed.add(line.id)
            log_event(
                db,
                "bank_transactions",
                bt.id,
                "UPDATE",
                new_values={
                    "event": "photographed_check_matched",
                    "transaction_line_id": line.id,
                    "check_evidence": choice["check_evidence"],
                },
            )
            matched += 1
            continue
        cands = candidate_lines(
            db, bank_account.account_id, bt.amount, bt.date, AUTO_WINDOW_DAYS, consumed
        )
        if bt.check_number:
            by_ref = [c for c in cands if c["reference"] == bt.check_number]
            if by_ref:
                cands = by_ref
        if not cands:
            continue
        nearest = [c for c in cands if c["days_off"] == cands[0]["days_off"]]
        if len(nearest) != 1:
            continue
        line = db.query(TransactionLine).get(nearest[0]["line_id"])
        _link(bt, line, "auto")
        consumed.add(line.id)
        matched += 1
    return matched


def match(db: Session, bt: BankTransaction, line_id: int) -> BankTransaction:
    acct = _feed_account(db, bt)
    if bt.transaction_line_id:
        raise HTTPException(status_code=400, detail="Statement line is already matched")
    line = (
        db.query(TransactionLine)
        .filter(TransactionLine.id == line_id)
        .with_for_update()
        .first()
    )
    if not line or line.account_id != acct.id:
        raise HTTPException(
            status_code=400, detail="That ledger line is not on this account"
        )
    amount = _q(bt.amount)
    have = line.debit if amount > 0 else line.credit
    if _q(have) != abs(amount):
        raise HTTPException(
            status_code=400,
            detail="Amounts differ; match needs the same amount on the same side",
        )
    txn = db.get(Transaction, line.transaction_id)
    if (
        txn is None
        or (txn.source_type or "").endswith("_void")
        or txn.id in voided_transaction_ids(db, {txn.id})
    ):
        raise HTTPException(400, "A voided posting cannot be matched")
    if line.reconciliation_id:
        raise HTTPException(
            status_code=400, detail="That line is in a completed reconciliation"
        )
    taken = (
        db.query(BankTransaction.id)
        .filter(BankTransaction.transaction_line_id == line.id)
        .first()
    )
    if taken:
        raise HTTPException(
            status_code=400,
            detail="That ledger line is already matched to another statement line",
        )
    _link(bt, line, "manual")
    return bt


def unmatch(db: Session, bt: BankTransaction) -> BankTransaction:
    if bt.match_status == "added":
        raise HTTPException(
            status_code=400,
            detail="This line was posted from the feed; void the entry instead",
        )
    if not bt.transaction_line_id:
        raise HTTPException(status_code=400, detail="Statement line is not matched")
    line = db.query(TransactionLine).get(bt.transaction_line_id)
    if line is not None:
        if line.reconciliation_id:
            raise HTTPException(
                status_code=400, detail="That line is in a completed reconciliation"
            )
        line.cleared = False
    bt.transaction_id = None
    bt.transaction_line_id = None
    bt.match_status = "unmatched"
    return bt


def vendor_named(db: Session, name: str | None) -> Vendor | None:
    """The vendor whose name is `name`, ignoring capitals and the spaces
    around it: an active one first, else an inactive one (its history is
    still its own). None for an empty name or no such vendor."""
    key = (name or "").strip().lower()
    if not key:
        return None
    return (
        db.query(Vendor)
        .filter(func.lower(func.trim(Vendor.name)) == key)
        .order_by(Vendor.is_active.desc(), Vendor.id)
        .first()
    )


def _entry_vendor(
    db: Session,
    bt: BankTransaction,
    payee: str | None,
    vendor_id: int | None,
    rule_vendor: bool = True,
) -> Vendor | None:
    """The vendor a feed line posts to (#491): the one asked for; else the
    one named by the bank rule the statement line follows (#493), unless
    `rule_vendor` is False (money in whose rule names a customer, #1075);
    else the vendor its payee names."""
    from app.services.bank_rules_engine import rule_for

    if vendor_id is not None:
        vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found")
        return vendor
    rule = rule_for(db, bt.payee, bt.amount, bt.description) if rule_vendor else None
    if rule is not None and rule.vendor_id:
        vendor = db.query(Vendor).filter(Vendor.id == rule.vendor_id).first()
        if vendor is not None:
            return vendor
    return vendor_named(db, payee)


def add(
    db: Session,
    bt: BankTransaction,
    category_account_id: int | None = None,
    payee: str | None = None,
    memo: str | None = None,
    class_id: int | None = None,
    job_id: int | None = None,
    vendor_id: int | None = None,
    splits: list | None = None,
    customer_id: int | None = None,
    cost_code_id: int | None = None,
    cost_type: str | None = None,
) -> BankTransaction:
    """Post the statement line as a register entry and link it. The entry
    names the vendor asked for, or the one whose name is the payee (#491);
    a payee no vendor has is left as text, and the review row offers to
    make it one (`attach_vendors`).

    With `splits` ([(account, amount, memo[, dims]), …] adding up to the
    statement amount, #584) the other side is several accounts — a provider
    payout clears its clearing account and books the fee. Splits replace the
    single category; the two are mutually exclusive.

    `cost_code_id` / `cost_type` (#1501): where on the job the cost belongs,
    checked against the job the entry ends up on (the one named, picked on
    the row or given by the rule), as a bill line's are; a split's lines
    carry their own."""
    acct = _feed_account(db, bt)
    if bt.transaction_line_id or bt.match_status == "added":
        raise HTTPException(
            status_code=400, detail="Statement line is already in the books"
        )
    from app.services.check_evidence_matching import refuse_duplicate_post

    refuse_duplicate_post(db, bt, acct.id)
    if splits:
        if category_account_id:
            raise HTTPException(
                status_code=400,
                detail="A split line replaces the category; pick one, not both",
            )
        category = splits[0][0]  # for post_bank_entry's account/transfer checks
    else:
        cat_id = category_account_id or bt.category_account_id
        if not cat_id:
            raise HTTPException(
                status_code=400, detail="Pick a category (account) to add this line"
            )
        category = db.query(Account).filter(Account.id == cat_id).first()
        if not category:
            raise HTTPException(status_code=404, detail="Category account not found")
    check_closing_date(db, bt.date)
    if not splits:
        # what the review row picked and kept on the line (#904), where the
        # caller named nothing; a split's lines carry their own
        class_id, job_id, vendor_id, customer_id, payee = _with_picks(
            db, bt, class_id, job_id, vendor_id, customer_id, payee
        )
    # the customer and memo the line's bank rule gives it (#1075), where
    # nothing was picked or typed; the customer only on money in, and there
    # it stands in for the rule's vendor
    rule_cust = rule_text = None
    if not splits:
        from app.services.bank_rules_engine import rule_customer, rule_for, rule_memo

        rule = rule_for(db, bt.payee, bt.amount, bt.description)
        rule_cust = rule_customer(db, rule, bt.amount)
        rule_text = rule_memo(rule)
        if customer_id is None and rule_cust is not None:
            customer_id = rule_cust.id
    # the memo typed on the row and kept on the line (#1049), where the
    # caller sent none, then the rule's; a payout's split lines carry their
    # own
    memo = (
        (memo or "").strip() or (None if splits else bt.pick_memo) or rule_text or None
    )
    typed = (payee or "").strip() or None
    vendor = _entry_vendor(
        db, bt, typed or bt.payee, vendor_id, rule_vendor=rule_cust is None
    )
    customer = db.get(Customer, customer_id) if customer_id and not splits else None
    # the name picked, or the rule's vendor, is the entry's payee, so the
    # register, the entry and every list by name show it; the bank's own
    # words stay on the entry as its memo
    payee = entry_payee(bt, typed, vendor, customer)
    if not memo and payee != bt.payee:
        memo = bt.description or bt.payee
    if not splits and (class_id is None or job_id is None):
        # the class and job the statement line's rule names (#675), where
        # the caller named none; a split's lines carry their own
        from app.services.bank_rules_engine import rule_dimensions

        rule_class, rule_job = rule_dimensions(db, bt.payee, bt.amount, bt.description)
        class_id = class_id if class_id is not None else rule_class
        job_id = job_id if job_id is not None else rule_job
    costs = None
    if not splits:
        from app.services.job_costing import job_line_costs

        # the cost code and cost type sent, else the row's kept picks, else
        # the rule's when the line goes on the rule's job (#1501)
        cost_code_id, cost_type = _entry_costs(db, bt, job_id, cost_code_id, cost_type)
        costs = job_line_costs(db, cost_code_id, cost_type, job_id)
    txn = post_bank_entry(
        db,
        acct,
        bt.date,
        bt.amount,
        category,
        payee=payee,
        memo=memo or bt.description,
        reference=bt.check_number,
        class_id=class_id,
        job_id=job_id,
        source_id=bt.id,
        splits=splits,
        customer_id=None if splits else customer_id,
        costs=costs,
    )
    if vendor is not None and txn.source_type == "bank_entry":
        # a transfer between two bank or card accounts has no vendor
        txn.vendor_id = vendor.id
    db.flush()
    line = (
        db.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == txn.id,
            TransactionLine.account_id == acct.id,
        )
        .first()
    )
    _link(bt, line, "added")
    if category_account_id and category_account_id != bt.category_account_id:
        # a category named for the line is a pick of its own, not the
        # rule's (#1578)
        bt.category_account_id = category_account_id
        bt.category_rule_id = None
    # the entry has them now; the line is out of To review (#904)
    clear_picks(bt)
    return bt


def entry_payee(bt: BankTransaction, typed, vendor, customer) -> str | None:
    """The payee a feed line posts with: a name typed for it; else, money
    in, the customer picked and then the vendor, money out the vendor (the
    one picked, the rule's or the one the bank text names) and then the
    customer; else the bank's text, as before."""
    if typed:
        return typed
    names = [customer, vendor] if _q(bt.amount) > 0 else [vendor, customer]
    for party in names:
        if party is not None and (party.name or "").strip():
            return party.name.strip()
    return bt.payee


# The review row's picks kept on a statement line (#904): the request
# field -> the line's column.
PICKS = {
    "class_id": "pick_class_id",
    "job_id": "pick_job_id",
    "vendor_id": "pick_vendor_id",
    "customer_id": "pick_customer_id",
    "payee": "pick_payee",
    "memo": "pick_memo",
    # where on the job the cost belongs (#1501)
    "cost_code_id": "pick_cost_code_id",
    "cost_type": "pick_cost_type",
}
COST_PICKS = ("cost_code_id", "cost_type")


def clear_picks(bt: BankTransaction) -> None:
    for column in PICKS.values():
        setattr(bt, column, None)


def set_picks(db: Session, bt: BankTransaction, picks: dict) -> BankTransaction:
    """Keep what a review row picked besides the category (#904): the
    class, the job, the vendor or customer, or a name typed that is no
    vendor's. Saved as picked, the way the category is (set_category), so
    another line's Add, Exclude, Match or Rule…, which draw the list again,
    and a reload keep them. Each key given is saved (None clears it); a key
    left out is left as it was. Each is checked as Add checks it: a live
    class and job, a vendor or an active customer that exists. A cost code
    and cost type (#1501) are checked as an entry's are (job_line_costs)
    against the job the line goes on: the one picked, else its rule's; a
    job cleared with no job left takes the kept ones off too."""
    from app.services.dimensions import require_dimensions

    if bt.transaction_line_id or bt.match_status == "added":
        raise HTTPException(
            status_code=400,
            detail="This statement line is already in the books; its picks can't change here",
        )
    require_dimensions(db, picks.get("class_id"), picks.get("job_id"))
    vendor_id = picks.get("vendor_id")
    if vendor_id is not None and db.get(Vendor, vendor_id) is None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    customer_id = picks.get("customer_id")
    if customer_id is not None:
        customer = db.get(Customer, customer_id)
        if customer is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        if not customer.is_active:
            raise HTTPException(
                status_code=422,
                detail=f"{customer.name} is inactive; pick another name",
            )
    _check_cost_picks(db, bt, picks)
    for key, value in picks.items():
        if key in ("payee", "memo"):
            value = (value or "").strip() or None
        setattr(bt, PICKS[key], value)
    return bt


def _check_cost_picks(db: Session, bt: BankTransaction, picks: dict) -> None:
    """The row's cost code and cost type (#1501) as the line will keep them,
    checked through job_line_costs against the job it goes on: the job
    picked (now or before), else the one its rule gives. A job taken off
    the row with no rule's job behind it takes them off too, as taking an
    entry off its job does. Changes `picks` in place for that."""
    sent = any(key in picks for key in COST_PICKS)
    job_sent = "job_id" in picks
    if not sent and not job_sent:
        return
    code = picks["cost_code_id"] if "cost_code_id" in picks else bt.pick_cost_code_id
    kind = picks["cost_type"] if "cost_type" in picks else bt.pick_cost_type
    if code is None and kind is None:
        return
    job_id = picks["job_id"] if job_sent else bt.pick_job_id
    if job_id is None:
        from app.services.bank_rules_engine import rule_dimensions

        job_id = rule_dimensions(db, bt.payee, bt.amount, bt.description)[1]
    if not sent:
        # the job changed alone: the kept pair stays while there is a job
        if job_id is None:
            picks["cost_code_id"] = picks["cost_type"] = None
        return
    from app.services.job_costing import job_line_costs

    job_line_costs(db, code, kind, job_id)


def _entry_costs(db, bt, job_id, cost_code_id, cost_type):
    """The cost code and cost type a line added from the feed posts with
    (#1501): the ones sent (either one sets both), else the row's kept
    picks, else the rule's when the line goes on the rule's job
    (rule_costs): the row's pick wins, as it does for the job. A kept pick
    on a line with no job, or whose code or type is gone since, is passed
    over, as a kept job that is gone is (_with_picks)."""
    if cost_code_id is not None or cost_type is not None:
        return cost_code_id, cost_type
    if job_id is None:
        return None, None
    if bt.pick_cost_code_id is not None or bt.pick_cost_type is not None:
        from app.models.cost_codes import CostCode
        from app.services.job_costing import read_cost_type_map

        code, kind = bt.pick_cost_code_id, bt.pick_cost_type
        if code is not None and db.get(CostCode, code) is None:
            code = None
        if kind is not None and kind not in read_cost_type_map(db):
            kind = None
        if code is not None or kind is not None:
            return code, kind
    from app.services.bank_rules_engine import rule_costs, rule_for

    return rule_costs(db, rule_for(db, bt.payee, bt.amount, bt.description), job_id)


def _with_picks(db, bt, class_id, job_id, vendor_id, customer_id, payee):
    """The add call's class, job, vendor, customer and payee, each one the
    caller left out taken from the line's kept picks (#904). A pick whose
    record is gone since is passed over; one used is checked as a picked
    one is (a live class and job of the customer named, an active
    customer)."""
    from app.services.dimensions import require_dimensions
    from app.models.classes import TxnClass
    from app.models.jobs import Job

    used = False

    def kept(value, column, model=None):
        nonlocal used
        if value is not None:
            return value
        pick = getattr(bt, column)
        if pick is None or (model is not None and db.get(model, pick) is None):
            return None
        used = True
        return pick

    class_id = kept(class_id, "pick_class_id", TxnClass)
    job_id = kept(job_id, "pick_job_id", Job)
    vendor_id = kept(vendor_id, "pick_vendor_id", Vendor)
    customer_id = kept(customer_id, "pick_customer_id", Customer)
    if not payee and bt.pick_payee:
        payee, used = bt.pick_payee, True
    if used:
        require_dimensions(db, class_id, job_id, customer_id)
        customer = db.get(Customer, customer_id) if customer_id else None
        if customer is not None and not customer.is_active:
            raise HTTPException(
                status_code=422,
                detail=f"{customer.name} is inactive; pick another name",
            )
    return class_id, job_id, vendor_id, customer_id, payee


def entry_vendors(db: Session, rows) -> dict[int, Vendor]:
    """The vendor on each added statement line's entry, by line id."""
    txn_ids = {r.transaction_id for r in rows if r.transaction_id}
    if not txn_ids:
        return {}
    pairs = (
        db.query(Transaction.id, Vendor)
        .join(Vendor, Transaction.vendor_id == Vendor.id)
        .filter(Transaction.id.in_(txn_ids))
        .all()
    )
    by_txn = dict(pairs)
    return {r.id: by_txn[r.transaction_id] for r in rows if r.transaction_id in by_txn}


def needs_vendor(db: Session, bt: BankTransaction) -> bool:
    """An added line whose entry is money out, has a payee and names no
    vendor: the one the review row offers to make a vendor of."""
    if bt.match_status != "added" or not bt.transaction_id or bt.amount >= 0:
        return False
    txn = db.query(Transaction).filter(Transaction.id == bt.transaction_id).first()
    return bool(
        txn
        and txn.source_type == "bank_entry"
        and txn.vendor_id is None
        and (txn.description or "").strip()
        and txn.description != BANK_ENTRY_HEADER
    )


def attach_vendors(db: Session, line_ids: list[int]) -> dict:
    """Name a vendor on the entries these added feed lines posted (#491):
    the vendor their payee names, made when there is none, the way the
    register's "Add X as a vendor?" makes one. A line not added from the
    feed, money in, a transfer or an entry that already names a vendor is
    left as it is. Returns the vendors made and the entries linked."""
    rows = (
        db.query(BankTransaction)
        .filter(BankTransaction.id.in_(line_ids or [-1]))
        .order_by(BankTransaction.id)
        .all()
    )
    created, linked = [], 0
    for bt in rows:
        if not needs_vendor(db, bt):
            continue
        txn = db.query(Transaction).get(bt.transaction_id)
        name = txn.description.strip()
        vendor = vendor_named(db, name)
        if vendor is None:
            vendor = Vendor(name=name)
            db.add(vendor)
            db.flush()
            created.append({"id": vendor.id, "name": vendor.name})
        txn.vendor_id = vendor.id
        linked += 1
    db.flush()
    return {"created": created, "linked": linked}


def set_category(
    db: Session, bt: BankTransaction, category_account_id: int | None
) -> BankTransaction:
    """Keep the category picked for a statement line in the review list.

    Picks used to live only in the page's dropdown until that line's own
    Add was pressed: Add all posted just the rule-categorised lines and a
    reload lost the rest (exploratory 2.17.3, W-M12). A pick is saved as it
    is made, so Add all and the next visit both see it."""
    if bt.transaction_line_id or bt.match_status == "added":
        raise HTTPException(
            status_code=400,
            detail="This statement line is already in the books; its category can't change here",
        )
    # a category picked or cleared by hand names no rule (#1578): no rule
    # run replaces it, and deleting or changing a rule leaves it be
    if category_account_id is None:
        bt.category_account_id = None
        bt.category_rule_id = None
        return bt
    category = db.query(Account).filter(Account.id == category_account_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category account not found")
    ba = bt.bank_account or db.query(BankAccount).get(bt.bank_account_id)
    if ba and ba.account_id == category.id:
        raise HTTPException(
            status_code=400,
            detail="Pick a category other than the account the statement is for",
        )
    bt.category_account_id = category.id
    bt.category_rule_id = None
    return bt


def exclude(bt: BankTransaction) -> BankTransaction:
    if bt.transaction_line_id:
        raise HTTPException(status_code=400, detail="Unmatch it first")
    bt.match_status = "excluded"
    return bt


def restore(bt: BankTransaction) -> BankTransaction:
    """Back to To review: a line the user excluded, or one an import set
    aside as already in the books (bank_dedupe.IN_BOOKS)."""
    from app.services.bank_dedupe import EXCLUDED

    if bt.match_status not in EXCLUDED:
        raise HTTPException(status_code=400, detail="Statement line is not excluded")
    bt.match_status = "unmatched"
    return bt


def add_all(
    db: Session,
    bank_account: BankAccount,
    picks: dict | None = None,
    only: list[int] | None = None,
) -> dict:
    """Add every unmatched line that already carries a category (from a
    rule or the user). Lines that cannot post are reported, not fatal.
    `picks` ({line id: {"class_id", "job_id", "vendor_id", "customer_id",
    "payee", "memo", "cost_code_id", "cost_type"}}, #671, #1501) is what
    each review row chose besides its category. With `only` (Add selected, #1053) just those lines are
    added; one of them with no category, or no longer waiting, is reported
    with the reason instead of being passed over in silence."""
    picks = picks or {}
    q = db.query(BankTransaction).filter(
        BankTransaction.bank_account_id == bank_account.id
    )
    if only is None:
        q = q.filter(
            BankTransaction.match_status == "unmatched",
            BankTransaction.category_account_id.isnot(None),
        )
    else:
        q = q.filter(BankTransaction.id.in_(only or [-1]))
    rows = q.order_by(BankTransaction.date, BankTransaction.id).all()
    added, skipped, no_vendor = 0, [], []

    def skip(bt, reason):
        # each line not added is named by its date, the bank's text and
        # its amount, for the page to say which one and why (W-190)
        skipped.append(
            {
                "id": bt.id,
                "reason": reason,
                "date": bt.date.isoformat() if bt.date else None,
                "payee": bt.payee or bt.description or None,
                "amount": str(bt.amount),
            }
        )

    if only is not None:
        found = {bt.id for bt in rows}
        skipped += [
            {"id": i, "reason": "That line is not on this feed's To review list"}
            for i in dict.fromkeys(only)
            if i not in found
        ]
        waiting = []
        for bt in rows:
            if bt.transaction_line_id or bt.match_status in ("added", "auto", "manual"):
                skip(bt, "That line is already in the books")
            elif bt.match_status != "unmatched":
                skip(bt, "That line is excluded; restore it to add it")
            else:
                waiting.append(bt)
        rows = waiting
    for bt in rows:
        try:
            with db.begin_nested():
                add(db, bt, **picks.get(bt.id, {}))
            added += 1
        except HTTPException as exc:
            skip(bt, exc.detail)
            continue
        if needs_vendor(db, bt):
            no_vendor.append(bt.id)
    # the lines whose payee is no vendor yet, for the page to offer them
    return {"added": added, "skipped": skipped, "without_vendor": no_vendor}
