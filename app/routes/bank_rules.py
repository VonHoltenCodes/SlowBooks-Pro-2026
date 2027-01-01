# ============================================================================
# Bank Rules — auto-categorize imported bank transactions
# Phase 10: Quick Wins + Medium Effort Features
# ============================================================================

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._helpers import reject_null_updates
from app.models.accounts import Account
from app.models.bank_rules import BankRule
from app.models.classes import TxnClass
from app.models.cost_codes import CostCode
from app.models.contacts import Customer, Vendor
from app.models.jobs import Job
from app.models.banking import BankAccount, BankTransaction
from app.schemas.bank_rules import BankRuleCreate, BankRuleUpdate, BankRuleResponse
from app.services.account_label import account_label
from app.services.accounting import _q
from app.services.dimensions import require_dimensions
from app.services.settings_service import use_account_numbers

router = APIRouter(prefix="/api/bank-rules", tags=["bank-rules"])


def _out(db: Session, rules: list[BankRule]) -> list[BankRuleResponse]:
    """The rules with their account's and vendor's names (#493), and their
    class's and job's (#675)."""
    acct_ids = {r.account_id for r in rules if r.account_id}
    vendor_ids = {r.vendor_id for r in rules if r.vendor_id}
    accounts = (
        {a.id: a for a in db.query(Account).filter(Account.id.in_(acct_ids))}
        if acct_ids
        else {}
    )
    vendors = (
        {v.id: v.name for v in db.query(Vendor).filter(Vendor.id.in_(vendor_ids))}
        if vendor_ids
        else {}
    )
    class_ids = {r.class_id for r in rules if r.class_id}
    job_ids = {r.job_id for r in rules if r.job_id}
    classes = (
        {c.id: c.name for c in db.query(TxnClass).filter(TxnClass.id.in_(class_ids))}
        if class_ids
        else {}
    )
    jobs = (
        {j.id: j.full_name for j in db.query(Job).filter(Job.id.in_(job_ids))}
        if job_ids
        else {}
    )
    customer_ids = {r.customer_id for r in rules if r.customer_id}
    customers = (
        {c.id: c.name for c in db.query(Customer).filter(Customer.id.in_(customer_ids))}
        if customer_ids
        else {}
    )
    code_ids = {r.cost_code_id for r in rules if r.cost_code_id}
    codes = (
        {c.id: c.label for c in db.query(CostCode).filter(CostCode.id.in_(code_ids))}
        if code_ids
        else {}
    )
    numbered = use_account_numbers(db)
    out = []
    for r in rules:
        resp = BankRuleResponse.model_validate(r)
        # a rule that reads the payee alone has no description pattern: one
        # stored from before (a box hidden under "any") is not shown, so it
        # cannot come back when AND or OR is chosen on the form
        if (r.description_join or "none") == "none":
            resp.description_pattern = None
        a = accounts.get(r.account_id)
        if a is not None:
            resp.account_name = account_label(a.account_number, a.name, numbered)
        resp.vendor_name = vendors.get(r.vendor_id)
        resp.class_name = classes.get(r.class_id)
        resp.job_name = jobs.get(r.job_id)
        resp.customer_name = customers.get(r.customer_id)
        resp.cost_code_name = codes.get(r.cost_code_id)
        out.append(resp)
    return out


# the most a rule's memo holds: the memo a To review line keeps for its
# entry (#1049) holds as much
MEMO_MAX = 500


def _check_refs(db: Session, fields: dict, rule: BankRule | None = None) -> None:
    """Each record a rule names exists. `rule` is the rule being edited, so
    a field the edit leaves out is checked as the rule has it."""
    keys = ("pattern", "description_join", "description_pattern")
    if any(k in fields for k in keys):
        # a pattern of only `*` or spaces matched nothing and was saved
        # anyway (W-193); with the description joined, the description
        # pattern needs text and the payee pattern may be blank
        from app.services.bank_rules_engine import rule_problem

        if "description_pattern" in fields:
            fields["description_pattern"] = (
                fields["description_pattern"] or ""
            ).strip() or None
        now = {k: fields[k] if k in fields else getattr(rule, k, None) for k in keys}
        problem = rule_problem(
            now["pattern"], now["description_join"], now["description_pattern"]
        )
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    # the payee alone ("any"): the description box is hidden and never read,
    # so a save keeps no description pattern, whatever was sent or stored
    join = (
        fields["description_join"]
        if "description_join" in fields
        else getattr(rule, "description_join", None)
    )
    if (join or "none") == "none" and (
        fields.get("description_pattern") is not None
        or getattr(rule, "description_pattern", None) is not None
    ):
        fields["description_pattern"] = None
    if fields.get("vendor_id") is not None and not db.get(Vendor, fields["vendor_id"]):
        raise HTTPException(status_code=404, detail="Vendor not found")
    if fields.get("account_id") is not None and not db.get(
        Account, fields["account_id"]
    ):
        raise HTTPException(status_code=404, detail="Account not found")
    if "memo" in fields:
        # a blank memo is no memo
        memo = (fields["memo"] or "").strip() or None
        if memo is not None and len(memo) > MEMO_MAX:
            raise HTTPException(
                status_code=422,
                detail=f"A rule's memo can be at most {MEMO_MAX} characters; "
                f"this one has {len(memo)}.",
            )
        fields["memo"] = memo
    # a rule's amount (#1351), kept to the cent; the smallest can't pass
    # the largest, as the rule (or the edit) has them, or it would match
    # nothing
    for key in ("amount_min", "amount_max"):
        if fields.get(key) is not None:
            fields[key] = _q(fields[key])
    lo = (
        fields["amount_min"]
        if "amount_min" in fields
        else getattr(rule, "amount_min", None)
    )
    hi = (
        fields["amount_max"]
        if "amount_max" in fields
        else getattr(rule, "amount_max", None)
    )
    if lo is not None and hi is not None and _q(lo) > _q(hi):
        raise HTTPException(
            status_code=422,
            detail=f"The rule's Amount from ({_q(lo):,.2f}) is more than its "
            f"Amount to ({_q(hi):,.2f}), so it would match nothing; swap them "
            "or clear one.",
        )
    customer_id = fields.get("customer_id")
    if customer_id is not None:
        customer = db.get(Customer, customer_id)
        if customer is None:
            raise HTTPException(
                status_code=404,
                detail="That customer was not found; pick one from the list.",
            )
        # a rule keeps its own customer when it has since been made
        # inactive, as it keeps its vendor; a new pick must be active
        if not customer.is_active and (rule is None or rule.customer_id != customer_id):
            raise HTTPException(
                status_code=422,
                detail=f"{customer.name} is inactive; pick another customer.",
            )
    if rule is not None and "customer_id" not in fields:
        customer_id = rule.customer_id
    job_id = fields.get("job_id")
    if rule is not None and "job_id" not in fields:
        job_id = rule.job_id
    # a rule's class and job are refused in the words the feed and the
    # transfers use for the same class and job (#813); a job of another
    # customer than the rule's could never post on its line
    require_dimensions(db, class_id=fields.get("class_id"), job_id=fields.get("job_id"))
    if customer_id is not None and job_id is not None:
        job = db.get(Job, job_id)
        if job is not None and job.customer_id != customer_id:
            raise HTTPException(
                status_code=400,
                detail=f"The job {job.full_name} belongs to another customer "
                "than this rule's.",
            )
    _check_costs(db, fields, rule, job_id)


def _check_costs(db: Session, fields: dict, rule: BankRule | None, job_id) -> None:
    """A rule's cost code and cost type (#1501), as the rule will have them,
    checked as an entry's are (job_line_costs): a code on the chart, a type
    the company has, and only with the rule's job. An edit that takes the
    rule off its job and names neither takes them off too, as taking an
    entry off its job does. The type is kept as given (a blank one is the
    code's own when a line is added)."""
    from app.services.job_costing import job_line_costs

    sent = "cost_code_id" in fields or "cost_type" in fields
    code = (
        fields["cost_code_id"]
        if "cost_code_id" in fields
        else getattr(rule, "cost_code_id", None)
    )
    kind = (
        fields["cost_type"]
        if "cost_type" in fields
        else getattr(rule, "cost_type", None)
    )
    if code is None and kind is None:
        return
    if not sent:
        # an edit that leaves them out keeps them while the rule has a job
        if job_id is None:
            fields["cost_code_id"] = fields["cost_type"] = None
        return
    # an inactive code is taken, as on any line (job_line_costs)
    job_line_costs(db, code, kind, job_id)


@router.get("", response_model=list[BankRuleResponse])
def list_rules(db: Session = Depends(get_db)):
    return _out(
        db, db.query(BankRule).order_by(BankRule.priority.desc(), BankRule.name).all()
    )


@router.get("/{rule_id}", response_model=BankRuleResponse)
def get_rule(rule_id: int, db: Session = Depends(get_db)):
    rule = db.query(BankRule).filter(BankRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    return _out(db, [rule])[0]


@router.post("", response_model=BankRuleResponse, status_code=201)
def create_rule(data: BankRuleCreate, db: Session = Depends(get_db)):
    fields = data.model_dump()
    _check_refs(db, fields)
    rule = BankRule(**fields)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return _out(db, [rule])[0]


@router.put("/{rule_id}", response_model=BankRuleResponse)
def update_rule(rule_id: int, data: BankRuleUpdate, db: Session = Depends(get_db)):
    rule = db.query(BankRule).filter(BankRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    fields = reject_null_updates(BankRule, data.model_dump(exclude_unset=True))
    _check_refs(db, fields, rule)
    for key, val in fields.items():
        setattr(rule, key, val)
    db.flush()
    # the edited rule runs again (#1578): the To Review lines it set and no
    # longer matches lose the category, the ones it now matches with no
    # category are filled; a category picked by hand stays
    from app.services.bank_rules_engine import rerun_rule

    rerun_rule(db, rule)
    db.commit()
    db.refresh(rule)
    return _out(db, [rule])[0]


@router.delete("/{rule_id}")
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    """Delete the rule. The category it set on lines still waiting in To
    Review goes with it (#1578), and the other rules may fill them again;
    lines already in the books keep theirs. `lines_changed` counts the To
    Review lines whose category changed."""
    rule = db.query(BankRule).filter(BankRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    from app.services.bank_rules_engine import release_rule

    changed = release_rule(db, rule)
    db.flush()
    db.delete(rule)
    db.commit()
    return {"status": "deleted", "lines_changed": changed}


@router.post("/apply")
def apply_rules(
    bank_account_id: Optional[int] = Query(
        None,
        description="Run on this bank or card account's To Review only; "
        "left out, on every account's.",
    ),
    db: Session = Depends(get_db),
):
    """Run the active rules over the To Review statement lines of one bank
    or card account, or of every one (#1577; category only, adding to the
    books stays a click). A line with no category is filled and a category
    a rule set follows the rules; a category picked by hand is never
    replaced (#1578). `matched` counts the lines whose category changed,
    `total_unmatched` the lines waiting in To Review where the rules ran,
    and `accounts` the changes by account ({bank_account_id, name,
    changed}, most first), each account with a change, `name` being the
    account's name in the chart, as Banking shows it.

    The rest say what the rules found, so a run that changed nothing can
    say why: `active_rules` is how many rules ran and `rules_matched` the
    To Review lines some rule matches; of those, `already_set` had the
    rule's category before the run, `kept_by_hand` were left alone because
    their category was picked by hand, and `without_category` follow a rule
    that names no category."""
    from app.services.bank_rules_engine import apply_bank_rules_report

    if bank_account_id is not None and db.get(BankAccount, bank_account_id) is None:
        raise HTTPException(status_code=404, detail="Bank account not found")
    by_account, found = apply_bank_rules_report(db, bank_account_id)
    q = db.query(BankTransaction).filter(BankTransaction.match_status == "unmatched")
    if bank_account_id is not None:
        q = q.filter(BankTransaction.bank_account_id == bank_account_id)
    # each account by the name Banking shows it under, its own To Review's
    # heading: the account in the chart, so a run from Bank Rules and one
    # from that To Review name it the same way; the feed's own name only
    # for a feed with no account
    names = (
        {
            b.id: (b.account.name if b.account is not None else "") or b.name
            for b in db.query(BankAccount).filter(BankAccount.id.in_(by_account))
        }
        if by_account
        else {}
    )
    accounts = sorted(
        (
            {"bank_account_id": i, "name": names.get(i) or "", "changed": n}
            for i, n in by_account.items()
        ),
        key=lambda a: (-a["changed"], a["name"].lower()),
    )
    return {
        "matched": sum(by_account.values()),
        "total_unmatched": q.count(),
        "accounts": accounts,
        **found,
    }
