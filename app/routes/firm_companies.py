# ============================================================================
# SlowBooks Pro — the firm's staff across its companies (#1961, stage 2)
#
# For a firm administrator (Firm Staff):
#
#   POST /api/auth/firm/staff/{username}/companies   → start a run: put the
#        person in every company of the firm, take them out of every one,
#        or look at where they are
#   GET  /api/auth/firm/runs/{run_id}                → how far a run is, and
#        each company's answer
#   PUT  /api/auth/firm/staff/{username}/companies/{file} → one company: the
#        person's role there, or in/out
#
# Like the rest of /api/auth/firm/: outside the central gate, each checking
# the session itself; never an API token; 404 with no firm profile.
# ============================================================================

import logging
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app.routes import firm as firm_routes
from app.routes.firm import _firm_admin
from app.schemas.common import StrictModel
from app.services import firm_companies, firm_store

router = APIRouter(prefix="/api/auth/firm", tags=["firm"])
logger = logging.getLogger(__name__)

NOT_A_COMPANY = "That company is not on this install."


def start_person_run(me: str, username: str, action: str, role=None) -> str:
    """Start a run for a person, its refusals as answers."""
    username = firm_store.clean_username(username)
    try:
        return firm_companies.person_run(me, username, action, role)
    except firm_companies.Busy:
        raise HTTPException(
            status_code=409, detail=firm_companies.RUN_UNDER_WAY
        ) from None
    except firm_store.FirmError:
        raise HTTPException(
            status_code=404, detail=firm_store.NO_PERSON_MESSAGE
        ) from None


class PersonRun(StrictModel):
    action: Literal["add", "remove", "look"]
    # for "add": one role for every company; left out, the role the person
    # has in the firm
    role: Optional[str] = Field(None, max_length=30)


@router.post("/staff/{username}/companies", status_code=202)
def firm_staff_companies(request: Request, username: str, payload: PersonRun):
    """Put a person in every company the firm has ("add", with one role for
    all or, with no role, the one they have in the firm), take them out of
    every one ("remove": the row in each company is turned off, never
    deleted), or look at the companies they are in ("look").

    The answer is a run's id, at once; GET /api/auth/firm/runs/{id} says how
    far it is and gives each company's answer: done, already so, or skipped
    with the reason. A run can be made again: a company already as asked
    says so. A person already in a company keeps the role that company gave
    them. One run at a time."""
    from app.models.users import VALID_ROLES

    me = _firm_admin(request)
    if payload.role is not None and payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    role = payload.role if payload.action == "add" else None
    return {"run": start_person_run(me, username, payload.action, role)}


@router.get("/runs/{run_id}")
def firm_run(request: Request, run_id: str):
    """A run's progress, for the firm administrator who started it: its
    state ("running" or "finished"), how many companies are done of how
    many, the counts, and each company's answer so far."""
    # The run that removes the firm profile is read by its id alone: as it
    # goes, the administrator who started it loses their firm sign-in, and
    # at its end there is no firm profile. The id is random, was given to
    # that administrator only, and tells of that run alone.
    firm_routes._no_token(request)
    out = firm_companies.leave_run(run_id)
    if out is not None:
        return out
    me = _firm_admin(request)
    out = firm_companies.progress(run_id, me)
    if out is None:
        raise HTTPException(status_code=404, detail=firm_companies.NO_RUN)
    return out


class InOneCompany(StrictModel):
    role: Optional[str] = Field(None, max_length=30)
    is_active: Optional[bool] = None


@router.put("/staff/{username}/companies/{file}")
def firm_staff_in_company(
    request: Request, username: str, file: str, payload: InOneCompany
):
    """One company: change the person's role there, take them out
    (is_active false) or put them in (is_active true). The answer is that
    company's: done, already so, or skipped with the reason. The company's
    audit log gets the line, and the firm's log one of its own."""
    me = _firm_admin(request)
    username = firm_store.clean_username(username)
    directory = firm_store.load()
    if not directory or username not in directory["people"]:
        raise HTTPException(status_code=404, detail=firm_store.NO_PERSON_MESSAGE)
    company = next((c for c in firm_companies.listed() if c["file"] == file), None)
    if company is None:
        raise HTTPException(status_code=404, detail=NOT_A_COMPANY)
    result = firm_companies.in_one(
        company["file"],
        lambda db: firm_companies.change(
            db, directory, me, username, payload.role, payload.is_active
        ),
    )
    if result["outcome"] == firm_companies.DONE:
        firm_store.audit(
            me,
            "changed in one company",
            username,
            {
                "company": company["file"],
                "role": result.get("role"),
                "in": result.get("here") == "in",
            },
        )
    return {**company, **result}
