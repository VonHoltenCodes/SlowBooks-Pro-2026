# ============================================================================
# Brokerage (#1696): a real estate company's agents, commission plans and
# deals; the commission statement; closing a deal and reopening it.
# What each agent earns and owes is an administrator's to see, so app.main's
# role gate covers everything under /api/brokerage, reads included.
# See app/services/brokerage.py for the arithmetic and brokerage_closing.py
# for what is posted.
# ============================================================================

import json
from datetime import date as dt_date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.brokerage import (
    AgentCharge,
    BrokerageAgent,
    BrokerageDeal,
    BrokerageTeam,
    CommissionPlan,
    CommissionPlanFee,
    CommissionPlanTier,
    DealAgent,
    DealReferral,
    EarnestHeld,
    TrustAccount,
    TrustEntry,
    TrustOwnEntry,
    TrustStatement,
)
from app.models.accounts import Account
from app.models.contacts import Customer, Vendor
from app.models.jobs import Job
from app.routes._helpers import reject_null_updates
from app.routes._print import print_page
from app.schemas.brokerage import (
    AgentCreate,
    AgentUpdate,
    BillChargesIn,
    ChargeCreate,
    ChargeUpdate,
    CloseDealIn,
    CommissionPlanCreate,
    CommissionPlanUpdate,
    DealCreate,
    DealUpdate,
    EarnestHeldCreate,
    EarnestHeldUpdate,
    EscrowRecordIn,
    OwnFundsIn,
    TeamCreate,
    TeamUpdate,
    TrustAccountDetailsIn,
    TrustAccountIn,
    TrustEntryIn,
    TrustReceiptIn,
    TrustRulesIn,
    TrustStatementIn,
)
from app.services import brokerage as calc
from app.services import brokerage_closing as closing
from app.services import bank_check_details, trust, trust_rules
from app.services.jobs_service import (
    delete_job_setup,
    find_job,
    refuse_moving_a_carried_job,
)
from app.services.terminology import said

router = APIRouter(prefix="/api/brokerage", tags=["brokerage"])


def _refuse(message: str, status: int = 422):
    raise HTTPException(status_code=status, detail=message)


def _sent(model, data) -> dict:
    """What an edit sent, a null refused where the column takes none. A list
    it sent is whole, each row with the defaults it left out."""
    fields = reject_null_updates(model, data.model_dump(exclude_unset=True))
    for key in ("tiers", "fees", "agents", "referrals"):
        if key in fields:
            fields[key] = [row.model_dump() for row in getattr(data, key) or []]
    return fields


def _get(db: Session, model, row_id: int, what: str):
    row = db.get(model, row_id)
    if row is None:
        _refuse(f"{what} not found", 404)
    return row


def _columns(row) -> dict:
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


def _count(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def _name_free(db: Session, model, name: str, row_id: Optional[int], what: str):
    clash = (
        db.query(model)
        .filter(func.lower(model.name) == name.lower(), model.id != (row_id or 0))
        .first()
    )
    if clash:
        raise HTTPException(
            status_code=409,
            detail=said("There is already a " + what + " named {}.", name),
        )


# ---------------------------------------------------------------------------
# Commission plans
# ---------------------------------------------------------------------------


def _plan_use(db: Session, plan: CommissionPlan) -> str:
    """Why a plan can't be deleted; "" when it can."""
    agents = db.query(BrokerageAgent).filter_by(plan_id=plan.id).count()
    deals = db.query(DealAgent).filter_by(plan_id=plan.id).count()
    if not agents and not deals:
        return ""
    where = " and ".join(
        words
        for words, n in (
            (_count(agents, "agent"), agents),
            (_count(deals, "deal"), deals),
        )
        if n
    )
    return (
        f"{plan.name} is the plan of {where}, so it can't be deleted. Make it "
        "inactive instead."
    )


def _plan_response(db: Session, plan: CommissionPlan) -> dict:
    why = _plan_use(db, plan)
    return {
        **_columns(plan),
        "tiers": [
            {"threshold": t.threshold, "agent_percent": t.agent_percent}
            for t in plan.tiers
        ],
        "fees": [
            {
                **{
                    k: getattr(f, k)
                    for k in (
                        "name",
                        "kind",
                        "timing",
                        "percent",
                        "percent_of",
                        "amount",
                        "payee_vendor_id",
                    )
                },
                "payee_name": f.payee.name if f.payee else None,
            }
            for f in plan.fees
        ],
        "agent_count": db.query(BrokerageAgent).filter_by(plan_id=plan.id).count(),
        "can_delete": not why,
        "cannot_delete_reason": why,
    }


def _set_plan(db: Session, plan: CommissionPlan, fields: dict) -> None:
    tiers, fees = fields.pop("tiers", None), fields.pop("fees", None)
    for key, value in fields.items():
        setattr(plan, key, value)
    if tiers is not None:
        # by threshold: a tier kept keeps its row
        have = {t.threshold: t for t in plan.tiers}
        kept = []
        for t in tiers:
            row = have.get(t["threshold"]) or CommissionPlanTier(
                threshold=t["threshold"]
            )
            row.agent_percent = t["agent_percent"]
            kept.append(row)
        plan.tiers = kept
    if fees is not None:
        for fee in fees:
            if fee["payee_vendor_id"] is not None:
                _get(db, Vendor, fee["payee_vendor_id"], "The vendor a fee is paid to")
        plan.fees = [CommissionPlanFee(sort_order=n, **f) for n, f in enumerate(fees)]


@router.get("/plans")
def list_plans(include_inactive: bool = False, db: Session = Depends(get_db)):
    """The company's commission plans, each with its tiers and fees."""
    q = db.query(CommissionPlan)
    if not include_inactive:
        q = q.filter(CommissionPlan.is_active.is_(True))
    return [_plan_response(db, p) for p in q.order_by(CommissionPlan.name)]


@router.post("/plans", status_code=201)
def create_plan(data: CommissionPlanCreate, db: Session = Depends(get_db)):
    _name_free(db, CommissionPlan, data.name, None, "commission plan")
    plan = CommissionPlan()
    _set_plan(db, plan, data.model_dump())
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return _plan_response(db, plan)


@router.get("/plans/{plan_id}")
def get_plan(plan_id: int, db: Session = Depends(get_db)):
    return _plan_response(db, _get(db, CommissionPlan, plan_id, "Commission plan"))


@router.put("/plans/{plan_id}")
def update_plan(
    plan_id: int, data: CommissionPlanUpdate, db: Session = Depends(get_db)
):
    """Change a plan. Deals already closed keep the statement they closed
    with; one reopened is figured by the plan as it is then."""
    plan = _get(db, CommissionPlan, plan_id, "Commission plan")
    fields = _sent(CommissionPlan, data)
    if fields.get("name"):
        _name_free(db, CommissionPlan, fields["name"], plan.id, "commission plan")
    _set_plan(db, plan, fields)
    db.commit()
    db.refresh(plan)
    return _plan_response(db, plan)


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: int, db: Session = Depends(get_db)):
    plan = _get(db, CommissionPlan, plan_id, "Commission plan")
    why = _plan_use(db, plan)
    if why:
        _refuse(why, 409)
    db.delete(plan)
    db.commit()
    return {"message": "Commission plan deleted"}


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------


def _team_response(team: BrokerageTeam) -> dict:
    return {
        "id": team.id,
        "name": team.name,
        "is_active": team.is_active,
        "agent_count": len(team.agents),
        "lead_name": team.lead.name if team.lead else None,
    }


@router.get("/teams")
def list_teams(db: Session = Depends(get_db)):
    return [
        _team_response(t) for t in db.query(BrokerageTeam).order_by(BrokerageTeam.name)
    ]


@router.post("/teams", status_code=201)
def create_team(data: TeamCreate, db: Session = Depends(get_db)):
    _name_free(db, BrokerageTeam, data.name, None, "team")
    team = BrokerageTeam(name=data.name)
    db.add(team)
    db.commit()
    return _team_response(team)


@router.put("/teams/{team_id}")
def update_team(team_id: int, data: TeamUpdate, db: Session = Depends(get_db)):
    team = _get(db, BrokerageTeam, team_id, "Team")
    fields = reject_null_updates(BrokerageTeam, data.model_dump(exclude_unset=True))
    if fields.get("name"):
        _name_free(db, BrokerageTeam, fields["name"], team.id, "team")
    for key, value in fields.items():
        setattr(team, key, value)
    db.commit()
    return _team_response(team)


@router.delete("/teams/{team_id}")
def delete_team(team_id: int, db: Session = Depends(get_db)):
    team = _get(db, BrokerageTeam, team_id, "Team")
    if team.agents:
        _refuse(
            f"{team.name} has {_count(len(team.agents), 'agent')} on it. Take them "
            "off the team first.",
            409,
        )
    db.delete(team)
    db.commit()
    return {"message": "Team deleted"}


# ---------------------------------------------------------------------------
# Agents
# ---------------------------------------------------------------------------


def _charge_response(charge: AgentCharge) -> dict:
    billed = calc.billed(charge)
    return {
        "id": charge.id,
        "agent_id": charge.agent_id,
        "date": charge.date,
        "description": charge.description,
        "amount": charge.amount,
        "taken": calc.taken(charge),
        "taken_on": [
            {
                "deal_id": t.deal_id,
                "property_address": t.deal.property_address,
                "amount": t.amount,
            }
            for t in charge.taken
        ],
        "billed": billed,
        "invoice_id": charge.invoice_id if billed else None,
        "invoice_number": charge.invoice.invoice_number if billed else None,
        "owed": calc.still_owed(charge),
    }


def _agent_response(db: Session, agent: BrokerageAgent, detail: bool = False) -> dict:
    today = dt_date.today()
    ytd = calc.year_to_date(db, agent, today)
    deals = db.query(DealAgent).filter_by(agent_id=agent.id).count()
    out = {
        **_columns(agent),
        "name": agent.name,
        "team_name": agent.team.name if agent.team else None,
        "plan_name": agent.plan.name if agent.plan else None,
        "customer_name": agent.customer.name if agent.customer else None,
        "license_expired": bool(
            agent.license_expires and agent.license_expires < today
        ),
        "is_1099_vendor": bool(agent.vendor.is_1099_vendor),
        "plan_year_start": ytd.start,
        "plan_year_end": ytd.end,
        "year_commission": ytd.commission,
        "year_company_share": ytd.company_share,
        "owed": sum((owed for _c, owed in calc.open_charges(agent)), calc.ZERO),
        "deal_count": deals,
        "can_delete": not deals and not agent.charges,
        "cannot_delete_reason": (
            f"{agent.name} is on deals or has charges, so the agent can't be "
            "deleted. Make the agent inactive instead."
            if deals or agent.charges
            else ""
        ),
    }
    if detail:
        out["charges"] = [_charge_response(c) for c in agent.charges]
    return out


def _check_agent(db: Session, agent: BrokerageAgent) -> None:
    """The agent as it will be after the save holds together."""
    try:
        # a day every year has: a plan year can't start on February 29
        dt_date(2001, agent.plan_year_month or 1, agent.plan_year_day or 1)
    except ValueError:
        _refuse("The plan year must start on a day that every year has.")
    if agent.team_id is not None:
        _get(db, BrokerageTeam, agent.team_id, "Team")
    if agent.plan_id is not None:
        _get(db, CommissionPlan, agent.plan_id, "Commission plan")
    if agent.customer_id is not None:
        _get(db, Customer, agent.customer_id, "Customer")
    if agent.leads_team:
        if agent.team_id is None:
            _refuse("Choose the team this agent leads.")
        with db.no_autoflush:
            other = (
                db.query(BrokerageAgent)
                .filter(
                    BrokerageAgent.team_id == agent.team_id,
                    BrokerageAgent.leads_team.is_(True),
                    BrokerageAgent.id != (agent.id or 0),
                )
                .first()
            )
        if other is not None:
            _refuse(
                f"{other.name} already leads that team. Take the lead off "
                f"{other.name} first.",
                409,
            )
    if (agent.opening_commission or agent.opening_company_share) and (
        agent.opening_date is None
    ):
        _refuse(
            "Enter the date the figures so far are as of, so they count in the "
            "right plan year."
        )


@router.get("/agents")
def list_agents(include_inactive: bool = False, db: Session = Depends(get_db)):
    """The agents, each with what the plan year has brought in and what they
    still owe."""
    q = db.query(BrokerageAgent).join(Vendor, BrokerageAgent.vendor_id == Vendor.id)
    if not include_inactive:
        q = q.filter(BrokerageAgent.is_active.is_(True))
    return [_agent_response(db, a) for a in q.order_by(Vendor.name)]


@router.post("/agents", status_code=201)
def create_agent(data: AgentCreate, db: Session = Depends(get_db)):
    """An agent profile on a vendor, or on a new vendor of this name, made
    a 1099 vendor."""
    fields = data.model_dump(exclude={"name", "vendor_id"})
    if data.vendor_id is not None:
        vendor = _get(db, Vendor, data.vendor_id, "Vendor")
    else:
        if (
            db.query(Vendor)
            .filter(func.lower(Vendor.name) == data.name.lower())
            .first()
        ):
            raise HTTPException(
                status_code=409,
                detail=said(
                    "There is already a vendor named {}. Choose that vendor instead.",
                    data.name,
                ),
            )
        vendor = Vendor(name=data.name, is_1099_vendor=True, is_1099_eligible=True)
        db.add(vendor)
        db.flush()
    if db.query(BrokerageAgent).filter_by(vendor_id=vendor.id).first():
        _refuse(f"{vendor.name} already has an agent profile.", 409)
    agent = BrokerageAgent(vendor_id=vendor.id, **fields)
    _check_agent(db, agent)
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return _agent_response(db, agent, detail=True)


@router.get("/agents/{agent_id}")
def get_agent(agent_id: int, db: Session = Depends(get_db)):
    """One agent with every charge, taken, billed or still owed."""
    return _agent_response(db, _get(db, BrokerageAgent, agent_id, "Agent"), detail=True)


@router.put("/agents/{agent_id}")
def update_agent(agent_id: int, data: AgentUpdate, db: Session = Depends(get_db)):
    agent = _get(db, BrokerageAgent, agent_id, "Agent")
    fields = reject_null_updates(BrokerageAgent, data.model_dump(exclude_unset=True))
    with db.no_autoflush:
        for key, value in fields.items():
            setattr(agent, key, value)
        if agent.team_id is None:
            agent.leads_team = False
        _check_agent(db, agent)
    db.commit()
    db.refresh(agent)
    return _agent_response(db, agent, detail=True)


@router.delete("/agents/{agent_id}")
def delete_agent(agent_id: int, db: Session = Depends(get_db)):
    """Take the agent profile off a vendor; the vendor stays."""
    agent = _get(db, BrokerageAgent, agent_id, "Agent")
    why = _agent_response(db, agent)["cannot_delete_reason"]
    if why:
        _refuse(why, 409)
    db.delete(agent)
    db.commit()
    return {"message": "Agent deleted; the vendor is still on file"}


# ---------------------------------------------------------------------------
# What an agent owes
# ---------------------------------------------------------------------------


@router.post("/agents/{agent_id}/charges", status_code=201)
def create_charge(agent_id: int, data: ChargeCreate, db: Session = Depends(get_db)):
    """Something the agent owes the brokerage. Nothing posts until a closing
    takes it or it is billed."""
    agent = _get(db, BrokerageAgent, agent_id, "Agent")
    charge = AgentCharge(agent_id=agent.id, **data.model_dump())
    db.add(charge)
    db.commit()
    db.refresh(charge)
    return _charge_response(charge)


def _untouched(charge: AgentCharge, verb: str) -> None:
    if charge.taken or calc.billed(charge):
        how = "billed" if calc.billed(charge) else "taken out of a commission"
        _refuse(
            f"This charge has been {how}, so it can't be {verb}. "
            + (
                "Void the invoice first."
                if calc.billed(charge)
                else "Reopen the deal first."
            ),
            409,
        )


@router.put("/charges/{charge_id}")
def update_charge(charge_id: int, data: ChargeUpdate, db: Session = Depends(get_db)):
    charge = _get(db, AgentCharge, charge_id, "Charge")
    _untouched(charge, "changed")
    fields = reject_null_updates(AgentCharge, data.model_dump(exclude_unset=True))
    for key, value in fields.items():
        setattr(charge, key, value)
    db.commit()
    return _charge_response(charge)


@router.delete("/charges/{charge_id}")
def delete_charge(charge_id: int, db: Session = Depends(get_db)):
    charge = _get(db, AgentCharge, charge_id, "Charge")
    _untouched(charge, "deleted")
    db.delete(charge)
    db.commit()
    return {"message": "Charge deleted"}


@router.post("/agents/{agent_id}/charges/bill", status_code=201)
def bill_agent_charges(
    agent_id: int, data: BillChargesIn, db: Session = Depends(get_db)
):
    """An invoice to the agent for what is still owed on these charges."""
    agent = _get(db, BrokerageAgent, agent_id, "Agent")
    try:
        invoice_id = closing.bill_charges(
            db, agent, data.charge_ids, data.date or dt_date.today()
        )
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    db.refresh(agent)
    return {
        "invoice_id": invoice_id,
        "agent": _agent_response(db, agent, detail=True),
    }


# ---------------------------------------------------------------------------
# Deals
# ---------------------------------------------------------------------------

# What a closed deal still takes: words that are on no posting
_ALWAYS_EDITABLE = {
    "lead_source",
    "office",
    "notes",
    "closing_company",
    "closing_company_address",
    "closing_file_number",
}


def _deal_response(db: Session, deal: BrokerageDeal, detail: bool = False) -> dict:
    out = {k: v for k, v in _columns(deal).items() if k != "statement"}
    posted = bool(deal.bills or deal.close_seq is not None)
    in_trust = bool(deal.trust_entries)
    out |= {
        "customer_id": deal.job.customer_id,
        "customer_name": deal.job.customer.name,
        "job_name": deal.job.name,
        "side_words": calc.side_words(deal),
        "status_words": calc.STATUS_WORDS[deal.status],
        "gross_commission": calc.gross_commission(deal),
        "agent_names": [a.agent.name for a in deal.agents],
        "can_delete": not posted and not in_trust,
        "cannot_delete_reason": (
            "This deal has been closed, so what it posted is in the books. Mark it "
            "fell through instead of deleting it."
            if posted
            else (
                "Money was held in trust for this deal, so its ledger stays on "
                "file. Mark it fell through instead of deleting it."
                if in_trust
                else ""
            )
        ),
    }
    # the day it closed, not the day a reopened one was closed before
    if deal.status != "closed":
        out["last_closed_date"], out["closed_date"] = deal.closed_date, None
    if not detail:
        return out
    out["agents"] = [
        {
            **{
                k: getattr(a, k)
                for k in (
                    "id",
                    "agent_id",
                    "share_percent",
                    "plan_id",
                    "paid_at_closing",
                    "charges_limit",
                    "net_amount",
                )
            },
            "name": a.agent.name,
            "plan_name": (
                (a.plan or a.agent.plan).name if (a.plan or a.agent.plan) else None
            ),
        }
        for a in deal.agents
    ]
    out["referrals"] = [
        {
            **{
                k: getattr(r, k)
                for k in ("vendor_id", "percent", "amount", "paid_at_closing")
            },
            "name": r.vendor.name,
        }
        for r in deal.referrals
    ]
    out["bills"] = [
        {
            "id": b.bill.id,
            "bill_number": b.bill.bill_number,
            "vendor_name": b.bill.vendor.name,
            "total": b.bill.total,
            "balance_due": b.bill.balance_due,
            "status": b.bill.status.value,
        }
        for b in deal.bills
    ]
    out["cannot_reopen_reason"] = (
        closing.reopen_refusal(db, deal) if deal.status == "closed" else ""
    )
    out["trust"] = _trust_response(db, deal)
    out["earnest_held"] = [_columns(h) for h in deal.earnest_held]
    return out


def _trust_response(db: Session, deal: BrokerageDeal) -> dict:
    """The deal's ledger in each trust account, and whether the company has
    one at all."""
    lease = deal.deal_type == "lease"
    ledgers = []
    for account_id, rows in trust.ledger(deal).items():
        ledgers.append(
            {
                "account_id": account_id,
                "account_name": db.get(Account, account_id).name,
                "balance": trust.balance(deal, account_id),
                "entries": [
                    {
                        **_columns(r.entry),
                        "kind_words": trust.kind_words(r.entry.kind, lease),
                        "to_account_name": (
                            r.entry.to_account.name if r.entry.to_account else None
                        ),
                        "running": r.running,
                        "cannot_void_reason": trust.void_refusal(r.entry),
                    }
                    for r in rows
                ],
            }
        )
    return {
        "has_account": bool(trust.trust_account_ids(db)),
        "balance": trust.balance(deal),
        "commission_due": trust.commission_due(deal),
        "ledgers": ledgers,
        "state": trust_rules.deal_view(db, deal),
    }


def _job_name(db: Session, customer_id: int, address: str, job_id=None) -> str:
    """The deal's job is named for the property, numbered when the client
    already has a job of that name (the same house, sold twice)."""
    name, n = address, 1
    while True:
        clash = find_job(db, customer_id, name)
        if clash is None or clash.id == job_id:
            return name
        n += 1
        name = f"{address} ({n})"


def _site(deal: BrokerageDeal) -> str:
    return "\n".join(property_lines(deal))


def property_lines(deal: BrokerageDeal) -> list[str]:
    town = ", ".join(x for x in (deal.property_city, deal.property_state) if x)
    town = " ".join(x for x in (town, deal.property_zip) if x)
    return [x for x in (deal.property_address, town) if x]


def _set_deal(db: Session, deal: BrokerageDeal, fields: dict) -> None:
    agents, referrals = fields.pop("agents", None), fields.pop("referrals", None)
    customer_id = fields.pop("customer_id", None)
    # one of the two: naming the amount clears the percent
    if fields.get("commission_percent") is not None:
        fields["commission_amount"] = None
    elif fields.get("commission_amount") is not None:
        fields["commission_percent"] = None
    was_address = deal.property_address
    for key, value in fields.items():
        setattr(deal, key, value)
    if customer_id is not None:
        _get(db, Customer, customer_id, "Customer")
    if deal.job is None:
        deal.job = Job(
            customer_id=customer_id,
            name=_job_name(db, customer_id, deal.property_address),
            status="in_progress",
            is_taxable=True,
        )
    else:
        job = deal.job
        moving = customer_id is not None and customer_id != job.customer_id
        if moving:
            refuse_moving_a_carried_job(db, job)
        renamed = was_address != deal.property_address and job.name.startswith(
            was_address
        )
        if moving or renamed:
            to = customer_id if moving else job.customer_id
            base = deal.property_address if renamed else job.name
            job.name = _job_name(db, to, base, job.id)
            job.customer_id = to
    deal.job.site_address = _site(deal)
    deal.job.start_date = deal.contract_date
    deal.job.projected_end_date = deal.expected_closing_date
    if agents is not None:
        have = {a.agent_id: a for a in deal.agents}
        rows = []
        for n, a in enumerate(agents):
            _get(db, BrokerageAgent, a["agent_id"], "Agent")
            if a["plan_id"] is not None:
                _get(db, CommissionPlan, a["plan_id"], "Commission plan")
            row = have.get(a["agent_id"]) or DealAgent(agent_id=a["agent_id"])
            for key, value in a.items():
                setattr(row, key, value)
            row.sort_order = n
            rows.append(row)
        deal.agents = rows
    if referrals is not None:
        for r in referrals:
            _get(db, Vendor, r["vendor_id"], "The brokerage a referral fee is paid to")
        deal.referrals = [
            DealReferral(sort_order=n, **r) for n, r in enumerate(referrals)
        ]


@router.get("/deals")
def list_deals(
    status: Optional[str] = Query(None, pattern="^(pending|closed|fell_through)$"),
    agent_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    """The deals, the ones closing next first and then the latest closed."""
    q = db.query(BrokerageDeal)
    if status:
        q = q.filter(BrokerageDeal.status == status)
    if agent_id is not None:
        q = q.filter(BrokerageDeal.agents.any(DealAgent.agent_id == agent_id))
    rows = q.order_by(BrokerageDeal.id).all()
    far = dt_date.max
    pending = sorted(
        (d for d in rows if d.status == "pending"),
        key=lambda d: (d.expected_closing_date or far, d.id),
    )
    closed = sorted(
        (d for d in rows if d.status == "closed"),
        key=lambda d: (d.closed_date, d.close_seq or 0),
        reverse=True,
    )
    rest = [d for d in rows if d.status == "fell_through"]
    return [_deal_response(db, d) for d in pending + closed + rest]


@router.post("/deals", status_code=201)
def create_deal(data: DealCreate, db: Session = Depends(get_db)):
    """A deal, on a job of its own for the client."""
    deal = BrokerageDeal(status="pending")
    with db.no_autoflush:
        _set_deal(db, deal, data.model_dump())
        if deal.office is None and data.agents:
            # the deal counts for its first agent's office unless told otherwise
            deal.office = db.get(BrokerageAgent, data.agents[0].agent_id).office
    db.add(deal)
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


@router.get("/deals/{deal_id}")
def get_deal(deal_id: int, db: Session = Depends(get_db)):
    return _deal_response(db, _get(db, BrokerageDeal, deal_id, "Deal"), detail=True)


@router.put("/deals/{deal_id}")
def update_deal(deal_id: int, data: DealUpdate, db: Session = Depends(get_db)):
    """Change a deal. A closed one takes only its lead source, office, notes and
    the closing company's details; anything else means reopening it."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    fields = _sent(BrokerageDeal, data)
    if deal.status == "closed" and set(fields) - _ALWAYS_EDITABLE:
        _refuse(
            "This deal is closed. Reopen it to change more than its lead source, "
            "office, notes and closing company.",
            409,
        )
    status = fields.pop("status", None)
    with db.no_autoflush:
        if deal.status != "closed":
            _set_deal(db, deal, fields)
        else:
            for key, value in fields.items():
                setattr(deal, key, value)
    if status is not None and status != deal.status:
        deal.status = status
        deal.job.status = "in_progress" if status == "pending" else "not_awarded"
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


@router.delete("/deals/{deal_id}")
def delete_deal(deal_id: int, db: Session = Depends(get_db)):
    """Delete a deal that never closed, with its job when nothing else is on
    it; a job with anything on it stays."""
    from app.services.jobs_service import records_on_job

    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    why = _deal_response(db, deal)["cannot_delete_reason"]
    if why:
        _refuse(why, 409)
    job = deal.job
    db.query(TrustAccount).filter_by(deal_id=deal.id).update({"deal_id": None})
    db.delete(deal)
    db.flush()
    kept = _job_has_postings(db, job.id) or bool(records_on_job(db, job.id))
    if not kept:
        delete_job_setup(db, job.id)
        db.delete(job)
    db.commit()
    return {
        "message": (
            "Deal deleted. Its job stays: other records are on it."
            if kept
            else "Deal deleted"
        )
    }


def _job_has_postings(db: Session, job_id: int) -> bool:
    from app.models.transactions import Transaction, TransactionLine
    from app.services.memorized_service import refuse_if_memorized

    try:
        refuse_if_memorized(db, "Job", "job_id", job_id)
    except HTTPException:
        return True
    return bool(
        db.query(TransactionLine.id).filter(TransactionLine.job_id == job_id).first()
        or db.query(Transaction.id).filter(Transaction.job_id == job_id).first()
    )


# ---------------------------------------------------------------------------
# The statement, closing and reopening
# ---------------------------------------------------------------------------


def _figured(db: Session, deal: BrokerageDeal, on: Optional[dt_date]) -> dict:
    """A closed deal's statement as it was posted; an open one's as it would
    be if it closed on ``on`` (its expected closing date, or today)."""
    if deal.status == "closed":
        return {**json.loads(deal.statement), "posted": True}
    on = on or deal.expected_closing_date or dt_date.today()
    try:
        return {**calc.statement(db, deal, on), "posted": False}
    except calc.BrokerageProblem as exc:
        _refuse(str(exc))


@router.get("/deals/{deal_id}/statement")
def deal_statement(
    deal_id: int, on: Optional[dt_date] = None, db: Session = Depends(get_db)
):
    """The commission statement in full, before anything posts: the
    commission, each agent's part line by line, the company's share, and who
    is paid what and how. Posts nothing."""
    return _figured(db, _get(db, BrokerageDeal, deal_id, "Deal"), on)


@router.post("/deals/{deal_id}/close")
def close_deal(deal_id: int, data: CloseDealIn, db: Session = Depends(get_db)):
    """Post the statement: the commission, the charges taken, and a bill to
    each agent and outside brokerage the closing did not pay."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    try:
        closing.close(db, deal, data.date, data.deposit_account_id)
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


@router.post("/deals/{deal_id}/reopen")
def reopen_deal(deal_id: int, db: Session = Depends(get_db)):
    """Take back what the closing posted and make the deal pending, to be
    corrected and closed again."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    try:
        closing.reopen(db, deal)
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


def _printed(db: Session, deal: BrokerageDeal, on, template: str, title: str):
    from app import PRODUCT_NAME
    from app.services.payroll_documents import employer_block
    from app.services.pdf_service import _render, render_pdf
    from app.services.request_utils import content_disposition, file_name
    from app.services.settings_service import get_all_settings

    figured = _figured(db, deal, on)
    html = _render(
        template,
        get_all_settings(db),
        deal=deal,
        s=figured,
        on=dt_date.fromisoformat(figured["date"]),
        property_lines=property_lines(deal),
        side=calc.side_words(deal),
        client=deal.job.customer.name,
        price_label="Rent" if deal.deal_type == "lease" else "Price",
        employer=employer_block(db),
        prepared=dt_date.today(),
        product_name=PRODUCT_NAME,
        direct=[p for p in figured["payables"] if p["paid_at_closing"]],
    )
    return Response(
        content=render_pdf(html),
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(
                file_name(title, deal.property_address) + ".pdf"
            )
        },
    )


@router.get("/deals/{deal_id}/statement/pdf")
def deal_statement_pdf(
    deal_id: int, on: Optional[dt_date] = None, db: Session = Depends(get_db)
):
    """The commission statement, printed. Marked as not posted while the
    deal is open."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    return _printed(db, deal, on, "commission_statement.html", "Commission Statement")


@router.get("/deals/{deal_id}/disbursement/pdf")
def deal_disbursement_pdf(
    deal_id: int, on: Optional[dt_date] = None, db: Session = Depends(get_db)
):
    """The disbursement instruction for the closing company: who it pays out
    of this side's commission, and how much."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    return _printed(
        db,
        deal,
        on,
        "commission_disbursement.html",
        "Commission Disbursement Instruction",
    )


router.add_api_route(
    "/deals/{deal_id}/statement/print",
    print_page(deal_statement_pdf),
    methods=["GET"],
    response_class=HTMLResponse,
)
router.add_api_route(
    "/deals/{deal_id}/disbursement/print",
    print_page(deal_disbursement_pdf),
    methods=["GET"],
    response_class=HTMLResponse,
)


# ---------------------------------------------------------------------------
# Earnest money: trust accounts and the deals' ledgers in them
# ---------------------------------------------------------------------------


def _trust_account_response(db: Session, row: TrustAccount) -> dict:
    entries = db.query(TrustEntry).filter_by(account_id=row.account_id, voided=False)
    per_deal: dict[int, object] = {}
    for e in entries:
        per_deal[e.deal_id] = per_deal.get(e.deal_id, calc.ZERO) + trust.signed(e)
    why = trust.unmark_refusal(db, row)
    return {
        "id": row.id,
        "account_id": row.account_id,
        "name": row.account.name,
        "is_active": row.account.is_active,
        "book_balance": trust.book_balance(db, row.account),
        "held": trust.held_in(db, row.account_id),
        "own_funds": trust.own_balance(db, row.account_id),
        "deal_count": sum(1 for v in per_deal.values() if v),
        "can_unmark": not why,
        "cannot_unmark_reason": why,
    }


@router.get("/trust-accounts")
def list_trust_accounts(db: Session = Depends(get_db)):
    """The bank accounts marked as trust accounts: what each has in the books
    and what the deals' ledgers in it add up to."""
    rows = db.query(TrustAccount).join(Account).order_by(Account.name)
    return [_trust_account_response(db, r) for r in rows]


@router.post("/trust-accounts", status_code=201)
def mark_trust_account(data: TrustAccountIn, db: Session = Depends(get_db)):
    """Mark an empty bank account as a trust account. From then on only a
    deal's receipts and payments post to it."""
    try:
        row = trust.mark(db, data.account_id)
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    db.commit()
    return _trust_account_response(db, row)


@router.delete("/trust-accounts/{trust_id}")
def unmark_trust_account(trust_id: int, db: Session = Depends(get_db)):
    """An ordinary bank account again, while no deal has used it."""
    row = _get(db, TrustAccount, trust_id, "Trust account")
    why = trust.unmark_refusal(db, row)
    if why:
        _refuse(why, 409)
    name = row.account.name
    db.query(TrustStatement).filter_by(account_id=row.account_id).delete()
    db.delete(row)
    db.commit()
    return {"message": f"{name} is an ordinary bank account again"}


def _trust_detail(db: Session, row: TrustAccount) -> dict:
    """One trust account in full. The account number reads as its last four."""
    rule = trust_rules.rule_for(db)
    ctx = trust_rules.context(db)
    bank = bank_check_details.describe(db, row.account_id)
    own = trust.own_balance(db, row.account_id)
    deal = db.get(BrokerageDeal, row.deal_id) if row.deal_id else None
    return {
        **_trust_account_response(db, row),
        "bank_name": bank["bank_name"],
        "account_number_last_four": bank["account_number_last_four"],
        "bank_address": row.bank_address,
        "own_minimum": row.own_minimum,
        "own_minimum_proof": row.own_minimum_proof,
        "deal_id": row.deal_id,
        "deal_address": deal.property_address if deal else None,
        "own_warning": (
            f"Bank service charges have taken {calc.usd(-own)} more than the "
            "brokerage has put in, so money held for others is short by that much. "
            "Put it in."
            if own < 0
            else ""
        ),
        "own_entries": [
            {
                **_columns(r.entry),
                "kind_words": trust.own_words(r.entry),
                "other_account_name": r.entry.other_account.name,
                "running": r.running,
                "cannot_void_reason": trust.own_void_refusal(db, r.entry),
            }
            for r in trust.own_ledger(db, row.account_id)
        ],
        "rule": rule.heading if rule else None,
        "own_note": rule.own_note if rule else "",
        "items": (
            [i.as_dict() for i in rule.account_items(db, row, ctx)] if rule else []
        ),
        "months": rule.months(db, row, ctx) if rule else [],
    }


@router.get("/trust-rules")
def get_trust_rules(db: Session = Depends(get_db)):
    """The state whose trust account rules apply, what SlowBooks Pro has of
    them, and everything still to do under them on any deal or account."""
    code, chosen = trust_rules.current_state(db)
    rule = trust_rules.rule_for(db)
    return {
        "state": code,
        "chosen": chosen,
        "states": [
            {"code": c, "name": n, "has_rule": c in trust_rules.RULES}
            for c, n in sorted(trust_rules.states().items(), key=lambda s: s[1])
        ],
        "closed_days": trust_rules.closed_days(db),
        "rule": rule.heading if rule else None,
        "sentence": rule.responsible if rule else trust_rules.not_added(db),
        "records": [
            {"key": r.key, "title": r.title, "cite": r.cite, "takes": r.takes}
            for r in (rule.records if rule else ())
        ],
        "checklist": [
            {"text": text, "cite": cite}
            for text, cite in (rule.checklist if rule else ())
        ],
        "open": trust_rules.still_open(db),
    }


@router.put("/trust-rules")
def set_trust_rules(data: TrustRulesIn, db: Session = Depends(get_db)):
    """Choose the state whose rules apply (none: the company's own state), and
    the days, besides weekends and federal holidays, the bank was closed."""
    state = trust_rules.state_code(data.state)
    if data.state and state is None:
        _refuse("Choose a state from the list.")
    trust_rules.save(db, state, data.closed_days)
    db.commit()
    return get_trust_rules(db)


@router.get("/trust-accounts/{trust_id}")
def get_trust_account(trust_id: int, db: Session = Depends(get_db)):
    """One trust account: its bank, the brokerage's own money in it, and its
    monthly statements under the state's rule."""
    return _trust_detail(db, _get(db, TrustAccount, trust_id, "Trust account"))


@router.put("/trust-accounts/{trust_id}")
def update_trust_account(
    trust_id: int, data: TrustAccountDetailsIn, db: Session = Depends(get_db)
):
    """The bank's name and address, the account number (kept encrypted, as a
    check's is), the bank's minimum, and the one deal it was opened for."""
    row = _get(db, TrustAccount, trust_id, "Trust account")
    fields = data.model_dump(exclude_unset=True)
    if fields.get("deal_id") is not None:
        _get(db, BrokerageDeal, fields["deal_id"], "Deal")
    bank = {
        key: fields.pop(key) or ""
        for key in ("bank_name", "account_number")
        if key in fields
    }
    for key, value in fields.items():
        setattr(row, key, value)
    if bank:
        bank_check_details.save(db, row.account_id, bank)
    db.commit()
    return _trust_detail(db, row)


@router.post("/trust-accounts/{trust_id}/own-funds", status_code=201)
def enter_own_funds(trust_id: int, data: OwnFundsIn, db: Session = Depends(get_db)):
    """The brokerage's own money put into or taken out of the account, or the
    bank's service charge on it."""
    row = _get(db, TrustAccount, trust_id, "Trust account")
    rule = trust_rules.rule_for(db)
    fields = data.model_dump()
    try:
        trust.enter_own(
            db,
            row,
            on=fields.pop("date"),
            purpose=rule.own_purpose if rule else "",
            **fields,
        )
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    db.commit()
    return _trust_detail(db, row)


@router.post("/trust-own/{entry_id}/void")
def void_own_funds(entry_id: int, db: Session = Depends(get_db)):
    """Reverse an entry of the brokerage's own money. Both stay on file."""
    entry = _get(db, TrustOwnEntry, entry_id, "Entry")
    try:
        trust.void_own(db, entry)
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    db.commit()
    row = db.query(TrustAccount).filter_by(account_id=entry.account_id).one()
    return _trust_detail(db, row)


@router.post("/trust-accounts/{trust_id}/statements", status_code=201)
def save_trust_statement(
    trust_id: int, data: TrustStatementIn, db: Session = Depends(get_db)
):
    """The day a bank statement was received, and the day it was reconciled
    when that was not here. The same statement again replaces the dates."""
    row = _get(db, TrustAccount, trust_id, "Trust account")
    kept = (
        db.query(TrustStatement)
        .filter_by(account_id=row.account_id, statement_date=data.statement_date)
        .first()
    )
    if kept is None:
        kept = TrustStatement(account_id=row.account_id)
        db.add(kept)
    for key, value in data.model_dump().items():
        setattr(kept, key, value)
    db.commit()
    return _trust_detail(db, row)


@router.delete("/trust-statements/{statement_id}")
def delete_trust_statement(statement_id: int, db: Session = Depends(get_db)):
    kept = _get(db, TrustStatement, statement_id, "Statement")
    db.delete(kept)
    db.commit()
    return {"message": "Statement dates removed"}


def _check_deposited(deposited: Optional[dt_date], received: dt_date) -> None:
    if deposited is not None and deposited < received:
        _refuse("The money can't be deposited before it was received.")


@router.put("/deals/{deal_id}/escrow")
def update_escrow_record(
    deal_id: int, data: EscrowRecordIn, db: Session = Depends(get_db)
):
    """Who the parties are, when the brokerage had notice that the deal closed
    or ended, what the money is paid out under, and a dispute over it. Posts
    nothing, so a closed deal takes it too."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(deal, key, value)
    direction = (deal.direction_kind, deal.direction_date, deal.direction_note)
    problem = ""
    if any(direction) and not all(direction):
        problem = (
            "Enter what the money is paid out under, its date and who gave it, or "
            "none of them."
        )
    elif (deal.dispute_outcome is None) != (deal.dispute_outcome_date is None):
        problem = "Enter how the dispute ended and the day, or neither."
    elif deal.disputed_date is None and (deal.dispute_outcome or deal.dispute_note):
        problem = "Enter the day the dispute began."
    elif deal.dispute_outcome_date and deal.dispute_outcome_date < deal.disputed_date:
        problem = "A dispute can't end before it began."
    if problem:
        db.rollback()
        _refuse(problem)
    if "contract_date" in data.model_fields_set:
        deal.job.start_date = deal.contract_date
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


@router.put("/trust/{entry_id}")
def update_trust_receipt(
    entry_id: int, data: TrustReceiptIn, db: Session = Depends(get_db)
):
    """When a receipt was deposited, how it was paid and who for. Its amount
    and date are on the books: void it to change those."""
    entry = _get(db, TrustEntry, entry_id, "Trust entry")
    if entry.kind != "receipt" or entry.voided:
        _refuse("Only a receipt that is not void has these details.", 409)
    _check_deposited(data.deposited_date, entry.date)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(entry, key, value)
    db.commit()
    db.refresh(entry.deal)
    return _deal_response(db, entry.deal, detail=True)


@router.post("/deals/{deal_id}/trust", status_code=201)
def enter_trust(deal_id: int, data: TrustEntryIn, db: Session = Depends(get_db)):
    """Money taken in or paid out on the deal's trust ledger, which can't go
    below zero, or its commission moved to an operating account."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    fields = data.model_dump()
    _check_deposited(data.deposited_date, data.date)
    try:
        trust.enter(db, deal, on=fields.pop("date"), **fields)
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


@router.post("/trust/{entry_id}/void")
def void_trust(entry_id: int, db: Session = Depends(get_db)):
    """Reverse a receipt or payment. Both stay in the ledger and the audit
    log."""
    entry = _get(db, TrustEntry, entry_id, "Trust entry")
    deal = entry.deal
    try:
        trust.void(db, entry)
    except calc.BrokerageProblem as exc:
        db.rollback()
        _refuse(str(exc), 409)
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


@router.get("/trust/{entry_id}/receipt/pdf")
def trust_receipt_pdf(entry_id: int, db: Session = Depends(get_db)):
    """A receipt for earnest money taken in, to hand to who paid it."""
    from app import PRODUCT_NAME
    from app.services.payroll_documents import employer_block
    from app.services.pdf_service import _render, render_pdf
    from app.services.request_utils import content_disposition, file_name
    from app.services.settings_service import get_all_settings

    entry = _get(db, TrustEntry, entry_id, "Trust entry")
    if entry.kind != "receipt":
        _refuse("Only money taken in has a receipt.", 409)
    html = _render(
        "earnest_money_receipt.html",
        get_all_settings(db),
        entry=entry,
        deal=entry.deal,
        property_lines=property_lines(entry.deal),
        employer=employer_block(db),
        prepared=dt_date.today(),
        product_name=PRODUCT_NAME,
    )
    return Response(
        content=render_pdf(html),
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(
                file_name("Earnest Money Receipt", str(entry.id)) + ".pdf"
            )
        },
    )


router.add_api_route(
    "/trust/{entry_id}/receipt/print",
    print_page(trust_receipt_pdf),
    methods=["GET"],
    response_class=HTMLResponse,
)


# ---------------------------------------------------------------------------
# Earnest money someone else holds: a record, no posting
# ---------------------------------------------------------------------------


def _check_held(row: EarnestHeld) -> None:
    if (row.released_date is None) != (row.release_reason is None):
        _refuse(
            "Enter both the day the money was released and whether that was at the "
            "closing or because the deal fell through."
        )
    if row.released_to is not None and row.released_date is None:
        _refuse("Enter the day the money was released.")
    if row.released_date and row.delivered_date:
        if row.released_date < row.delivered_date:
            _refuse("The money can't be released before it was delivered.")


@router.post("/deals/{deal_id}/earnest-money", status_code=201)
def create_earnest_held(
    deal_id: int, data: EarnestHeldCreate, db: Session = Depends(get_db)
):
    """Earnest money a title company, attorney or anyone else holds for the
    deal. Nothing posts to the books."""
    deal = _get(db, BrokerageDeal, deal_id, "Deal")
    row = EarnestHeld(**data.model_dump())
    _check_held(row)
    deal.earnest_held.append(row)
    db.commit()
    db.refresh(deal)
    return _deal_response(db, deal, detail=True)


@router.put("/earnest-money/{held_id}")
def update_earnest_held(
    held_id: int, data: EarnestHeldUpdate, db: Session = Depends(get_db)
):
    row = _get(db, EarnestHeld, held_id, "Earnest money")
    fields = reject_null_updates(EarnestHeld, data.model_dump(exclude_unset=True))
    with db.no_autoflush:
        for key, value in fields.items():
            setattr(row, key, value)
        _check_held(row)
    db.commit()
    db.refresh(row.deal)
    return _deal_response(db, row.deal, detail=True)


@router.delete("/earnest-money/{held_id}")
def delete_earnest_held(held_id: int, db: Session = Depends(get_db)):
    row = _get(db, EarnestHeld, held_id, "Earnest money")
    db.delete(row)
    db.commit()
    return {"message": "Earnest money record deleted"}
