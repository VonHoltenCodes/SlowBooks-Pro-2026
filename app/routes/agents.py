"""Direct, scoped REST posting. No relay, MCP or model provider dependency.

The existing request-key table holds durable agent submissions, scoped to
the issuing token's immutable ID. The original transaction handlers do all
ledger validation; their commits are held until the entire batch succeeds.
"""

import hashlib
import json
from datetime import date

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Query,
    UploadFile,
)
from pydantic import ValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.api_tokens import ApiToken
from app.models.banking import BankAccount, BankTransaction
from app.models.contacts import Vendor
from app.models.accounts import Account
from app.models.transactions import Transaction, TransactionLine
from app.models.request_keys import RequestKey
from app.routes._roles import require_admin
from app.routes.expenses import create_expense
from app.routes.banking import (
    list_bank_accounts,
    list_bank_transactions,
    statement_add,
    statement_match,
    statement_candidates,
)
from app.routes.journal import create_manual_journal_entry
from app.routes.transfers import create_transfer
from app.schemas.agents import (
    AgentBatch,
    AgentConfig,
    AgentTransaction,
    ExtractedStatement,
)
from app.services import request_keys, bank_matching, check_images, file_store
from app.services.bank_register import voided_transaction_ids, payees_for
from app.services.ofx_import import import_transactions
from app.services.bank_posting import require_bank_account
from app.services.api_token_service import is_direct_agent_label, maker_gone
from app.services.audit import log_event
from app.services.agent_confidence import category_evidence
from app.services.closing_date import SESSION_INFO_KEY
from app.services.replace_transaction import _one_commit
from app.services.request_context import closing_date_password
from app.services.settings_service import get_setting_raw, set_setting

router = APIRouter(prefix="/api/agents", tags=["agents"])
MODE_KEY = "direct_agent_mode"
PREFIX = request_keys.AGENT_ROUTE_PREFIX
MAX_PDF_BYTES = 20 * 1024 * 1024


def _mode(db):
    mode = get_setting_raw(db, MODE_KEY)
    return "review" if mode == "review" else "disabled"


def _admin(request):
    if getattr(request.state, "token_principal", None):
        raise HTTPException(403, "A signed-in administrator is required.")
    require_admin(request)


def _agent(request):
    principal = getattr(request.state, "token_principal", None)
    if (
        not principal
        or not is_direct_agent_label(principal.get("label"))
        or principal.get("role") != "bookkeeper"
        or not principal.get("id")
    ):
        raise HTTPException(
            403, "A dedicated direct-agent bookkeeper token is required."
        )
    return principal


def _route(token_id):
    return f"{PREFIX}{token_id}"


def _lookup(db, submission_id, route=None, *, lock=False):
    query = db.query(RequestKey).filter(
        RequestKey.id == submission_id, RequestKey.route.startswith(PREFIX)
    )
    if route is not None:
        query = query.filter(RequestKey.route == route)
    if lock:
        query = query.with_for_update()
    row = query.first()
    if row is None:
        raise HTTPException(404, "Submission not found.")
    return row


def _body(row):
    return json.loads(row.response_json)


def _post(db, batch, actor, approved_preview=None):
    # Approvals use the very same accounting rules as an unattended agent.
    # In particular, an administrator's closing-date override is NOT passed
    # through when they approve a submission.
    previous_actor = db.info.get("acting_username")
    previous_password = db.info.pop(SESSION_INFO_KEY, None)
    ctx = closing_date_password.set(None)
    db.info["acting_username"] = actor
    results = []
    try:
        with _one_commit(db):
            # Serialize approvals that touch the same feed, including
            # competing matches to one ledger line. Lock in feed-ID order
            # before processing the requested order of individual entries.
            feed_ids = {
                item.expected_bank_account_id
                for item in batch.transactions
                if item.kind.startswith("statement_")
            }
            if feed_ids:
                db.query(BankAccount).filter(BankAccount.id.in_(feed_ids)).order_by(
                    BankAccount.id
                ).with_for_update().all()
            for index, item in enumerate(batch.transactions):
                if getattr(item.data, "pending_attachments", None):
                    raise HTTPException(
                        422,
                        "Use the submission check-images endpoint for check evidence.",
                    )
                if item.kind == "expense":
                    record = create_expense(
                        item.data, db, allow_duplicate_check_number=False
                    )
                elif item.kind == "journal":
                    record = create_manual_journal_entry(item.data, db, request=None)
                elif item.kind == "transfer":
                    record = create_transfer(item.data, db)
                else:
                    row = (
                        db.query(BankTransaction)
                        .filter_by(id=item.statement_id)
                        .with_for_update()
                        .first()
                    )
                    if not row:
                        raise HTTPException(404, "Statement line not found.")
                    if (row.bank_account_id, row.date, row.amount) != (
                        item.expected_bank_account_id,
                        item.expected_date,
                        item.expected_amount,
                    ):
                        raise HTTPException(
                            409, "Statement line changed; fetch it again."
                        )
                    if row.match_status != "unmatched" or row.transaction_line_id:
                        raise HTTPException(
                            409, "Statement line is not available for posting."
                        )
                    account = bank_matching._feed_account(db, row)
                    if approved_preview is not None:
                        reviewed = approved_preview[index]
                        if (
                            reviewed.get("ledger_account_id") != account.id
                            or reviewed.get("payee") != row.payee
                            or reviewed.get("description") != row.description
                            or reviewed.get("check_number") != row.check_number
                            or reviewed.get("import_id") != row.import_id
                        ):
                            raise HTTPException(
                                409,
                                "Statement details or linked ledger account changed; submit a new proposal.",
                            )
                    candidates = bank_matching.candidate_lines(
                        db, account.id, row.amount, row.date
                    )
                    if not account.is_active or not row.bank_account.is_active:
                        raise HTTPException(
                            409, "The bank feed or account is inactive."
                        )
                    if item.kind == "statement_add":
                        if approved_preview is not None:
                            current_categories = _categories(db, item)
                            if current_categories != reviewed.get("categories"):
                                raise HTTPException(
                                    409,
                                    "The reviewed category changed; submit a new proposal.",
                                )
                        if candidates:
                            raise HTTPException(
                                409,
                                "An existing ledger match may be available. Review candidates; do not add a duplicate.",
                            )
                        if not item.data.category_account_id and not item.data.splits:
                            raise HTTPException(
                                422, "Name the intended category or splits."
                            )
                        record = statement_add(row.id, item.data, db)
                    else:
                        match = next(
                            (
                                c
                                for c in candidates
                                if c["line_id"] == item.data.line_id
                            ),
                            None,
                        )
                        if not match or (
                            approved_preview is not None
                            and match != reviewed.get("match")
                        ):
                            raise HTTPException(
                                409,
                                "The ledger line is no longer an eligible candidate.",
                            )
                        record = statement_match(row.id, item.data, db)
                result = {
                    "kind": item.kind,
                    "id": record["id"] if isinstance(record, dict) else record.id,
                }
                if item.kind.startswith("statement_"):
                    result["transaction_id"] = record["transaction_id"]
                    result["match_status"] = record["match_status"]
                results.append(result)
        return results
    finally:
        closing_date_password.reset(ctx)
        if previous_password is not None:
            db.info[SESSION_INFO_KEY] = previous_password
        if previous_actor is not None:
            db.info["acting_username"] = previous_actor
        else:
            db.info.pop("acting_username", None)


def _categories(db, item):
    ids = ([item.data.category_account_id] if item.data.category_account_id else []) + [
        part.category_account_id for part in (item.data.splits or [])
    ]
    if not ids:
        raise HTTPException(422, "Name the intended category or splits.")
    accounts = []
    for account_id in ids:
        account = db.get(Account, account_id)
        if not account or not account.is_active:
            raise HTTPException(422, "An active category account is required.")
        accounts.append({"id": account.id, "name": account.name})
    return accounts


def _preview(db, batch):
    """Immutable proposal evidence, returned to the bot and human reviewer."""
    result = []
    for item in batch.transactions:
        entry = {"kind": item.kind}
        if item.kind.startswith("statement_"):
            row = db.get(BankTransaction, item.statement_id)
            if row is None:
                raise HTTPException(404, "Statement line not found.")
            if (
                (row.bank_account_id, row.date, row.amount)
                != (
                    item.expected_bank_account_id,
                    item.expected_date,
                    item.expected_amount,
                )
                or row.match_status != "unmatched"
                or row.transaction_line_id
            ):
                raise HTTPException(
                    409, "Statement line is no longer available as proposed."
                )
            account = bank_matching._feed_account(db, row)
            entry.update(
                {
                    "statement_id": row.id,
                    "payee": row.payee,
                    "description": row.description,
                    "check_number": row.check_number,
                    "import_source": row.import_source,
                    "import_id": row.import_id,
                    "date": row.date.isoformat(),
                    "amount": str(row.amount),
                    "bank_account": row.bank_account.name if row.bank_account else "",
                    "ledger_account_id": account.id,
                    "ledger_account_name": account.name,
                    "match_status": row.match_status,
                }
            )
            if item.kind == "statement_add":
                if bank_matching.candidate_lines(db, account.id, row.amount, row.date):
                    raise HTTPException(
                        409,
                        "An existing ledger match may be available. Review candidates first.",
                    )
                accounts = _categories(db, item)
                ids = [category["id"] for category in accounts]
                entry["categories"] = accounts
                entry["evidence"] = (
                    category_evidence(db, row, ids[0])
                    if len(ids) == 1
                    else {
                        "confidence": None,
                        "reason": "Split postings require manual review.",
                    }
                )
            else:
                acct = bank_matching._feed_account(db, row)
                choices = bank_matching.candidate_lines(
                    db, acct.id, row.amount, row.date
                )
                match = next(
                    (c for c in choices if c["line_id"] == item.data.line_id), None
                )
                if not match:
                    raise HTTPException(
                        409, "The ledger line is not an eligible candidate."
                    )
                entry["match"] = match
        result.append(entry)
    return result


def _submit(batch, request, db):
    principal = _agent(request)
    mode = _mode(db)
    if mode == "disabled":
        raise HTTPException(403, "Direct agent posting is disabled.")
    if not request.headers.get(request_keys.HEADER, "").strip():
        raise HTTPException(400, "Idempotency-Key is required.")
    for item in batch.transactions:
        if getattr(item.data, "pending_attachments", None):
            raise HTTPException(
                422, "Use the submission check-images endpoint for check evidence."
            )
    reservation = request_keys.reserve(
        db,
        request,
        _route(principal["id"]),
        batch.model_dump(exclude_unset=True),
        principal["label"],
    )
    if isinstance(reservation, JSONResponse):
        return reservation
    row = reservation.row
    # No direct agent can post without a human reviewing the exact batch.
    body = {
        "submission_id": row.id,
        "status": "pending",
        "submitted_by": principal["username"],
        "transactions": batch.model_dump(mode="json", exclude_unset=True)[
            "transactions"
        ],
        "preview": _preview(db, batch),
        "results": [],
    }
    status = 202
    request_keys.finish(db, reservation, status, body)
    log_event(
        db, "agent_submissions", row.id, "INSERT", new_values={"status": body["status"]}
    )
    db.commit()
    return JSONResponse(
        status_code=status, content=body, headers={request_keys.ECHO: reservation.key}
    )


@router.get("/capabilities")
def capabilities(request: Request, db: Session = Depends(get_db)):
    _agent(request)
    return {
        "mode": _mode(db),
        "transaction_types": [
            "expense",
            "journal",
            "transfer",
            "statement_add",
            "statement_match",
        ],
        "batch_limit": 50,
        "idempotency_required": True,
        "statement_mappings_require_review": True,
        "all_postings_require_review": True,
        "statement_line_limit": 1000,
        "pdf_upload_max_bytes": MAX_PDF_BYTES,
        "check_image_max_bytes": check_images.MAX_BYTES,
    }


@router.post("/transactions", status_code=201)
def submit_transaction(
    data: AgentTransaction, request: Request, db: Session = Depends(get_db)
):
    return _submit(AgentBatch(transactions=[data]), request, db)


@router.post("/transactions/batch", status_code=201)
def submit_batch(data: AgentBatch, request: Request, db: Session = Depends(get_db)):
    return _submit(data, request, db)


@router.get("/submissions/{submission_id}")
def submission(submission_id: int, request: Request, db: Session = Depends(get_db)):
    principal = _agent(request)
    return _body(_lookup(db, submission_id, _route(principal["id"])))


@router.post(
    "/submissions/{submission_id}/items/{item_index}/check-images", status_code=201
)
def attach_check_image(
    submission_id: int,
    item_index: int,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    principal = _agent(request)
    if _mode(db) == "disabled":
        raise HTTPException(403, "Direct agent posting is disabled.")
    data, fmt = check_images.read(file)
    if request.headers.get(request_keys.HEADER) != hashlib.sha256(data).hexdigest():
        raise HTTPException(400, "Use the check image SHA-256 as Idempotency-Key.")
    row = _lookup(db, submission_id, _route(principal["id"]), lock=True)
    # A no-op update obtains SQLite's write lock too (FOR UPDATE is a
    # PostgreSQL feature). Refresh after acquiring it so an approval cannot
    # leave a new photo stranded on an already-posted submission.
    db.query(RequestKey).filter_by(id=row.id).update(
        {RequestKey.status_code: RequestKey.status_code}, synchronize_session=False
    )
    db.refresh(row)
    body = _body(row)
    if not 0 <= item_index < len(body["transactions"]):
        raise HTTPException(404, "Submission item not found.")
    if body["status"] == "pending":
        attachment = check_images.save(
            db,
            check_images.PENDING,
            row.id,
            data,
            fmt,
            index=item_index,
        )
    elif body["status"] == "posted":
        result = body["results"][item_index]
        transaction_id = result.get("transaction_id", result["id"])
        if (
            not db.query(Transaction)
            .filter_by(id=transaction_id)
            .with_for_update()
            .first()
        ):
            raise HTTPException(404, "Posted transaction no longer exists.")
        attachment = check_images.save(
            db, check_images.POSTED, transaction_id, data, fmt
        )
    else:
        raise HTTPException(409, "This submission has been rejected.")
    answer = check_images.metadata(attachment)
    db.commit()
    return answer


@router.get("/review/{submission_id}/check-images/{attachment_id}")
def review_check_image(
    submission_id: int,
    attachment_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    _admin(request)
    row = _lookup(db, submission_id)
    attachment = (
        check_images.rows(db, check_images.PENDING, row.id)
        .filter_by(id=attachment_id)
        .first()
    )
    if not attachment:
        raise HTTPException(404, "Check image not found.")
    return file_store.attachment_response(db, attachment)


@router.get("/config")
def config(request: Request, db: Session = Depends(get_db)):
    _admin(request)
    return {"mode": _mode(db)}


@router.put("/config")
def configure(data: AgentConfig, request: Request, db: Session = Depends(get_db)):
    _admin(request)
    old_mode = _mode(db)
    set_setting(db, MODE_KEY, data.mode)
    log_event(
        db,
        "agent_config",
        0,
        "UPDATE",
        old_values={"mode": old_mode},
        new_values={"mode": data.mode},
    )
    db.commit()
    return {"mode": data.mode}


@router.get("/review")
def review(request: Request, db: Session = Depends(get_db)):
    _admin(request)
    rows = (
        db.query(RequestKey)
        .filter(RequestKey.route.startswith(PREFIX), RequestKey.status_code == 202)
        .order_by(RequestKey.id)
        .limit(100)
        .all()
    )
    bodies = []
    for row in rows:
        body = _body(row)
        body["check_images"] = [
            check_images.metadata(photo)
            for photo in check_images.rows(db, check_images.PENDING, row.id)
        ]
        bodies.append(body)
    return bodies


@router.post("/review/{submission_id}/{decision}")
def decide(
    submission_id: int, decision: str, request: Request, db: Session = Depends(get_db)
):
    _admin(request)
    if decision not in ("approve", "reject"):
        raise HTTPException(404, "Unknown decision.")
    row = _lookup(db, submission_id, lock=True)
    if row.status_code != 202:
        raise HTTPException(409, "This submission has already been decided.")
    # Conditional update claims the pending request. Concurrent approvals
    # cannot both post it. On any failure rollback restores pending status.
    claimed = (
        db.query(RequestKey)
        .filter(RequestKey.id == row.id, RequestKey.status_code == 202)
        .update({RequestKey.status_code: 102}, synchronize_session=False)
    )
    if claimed != 1:
        raise HTTPException(409, "This submission has already been decided.")
    body = _body(row)
    reviewer = db.info.get("acting_username") or "operator"
    if decision == "approve":
        if _mode(db) == "disabled":
            raise HTTPException(403, "Direct agent posting is disabled.")
        token = db.get(ApiToken, int(row.route.removeprefix(PREFIX)))
        if (
            not token
            or not token.is_active
            or not is_direct_agent_label(token.label)
            or token.role != "bookkeeper"
            or maker_gone(db, token)
        ):
            raise HTTPException(403, "The submitting credential no longer has access.")
        batch = AgentBatch.model_validate({"transactions": body["transactions"]})
        body["results"] = _post(db, batch, body["submitted_by"], body["preview"])
        check_images.link_approved(db, row.id, body["results"])
        body["status"] = "posted"
        status = 201
    else:
        body["status"] = "rejected"
        status = 200
    body["reviewed_by"] = reviewer
    # A SQL update above bypassed the identity map; refresh before assigning.
    db.refresh(row)
    row.status_code = status
    row.response_json = json.dumps(body)
    log_event(
        db,
        "agent_submissions",
        row.id,
        "UPDATE",
        old_values={"status": "pending"},
        new_values={
            "status": body["status"],
            "submitted_by": body["submitted_by"],
            "reviewed_by": reviewer,
        },
    )
    db.commit()
    return JSONResponse(status_code=status, content=body)


# Only bookkeeping history, not payroll runs or unrelated source tables.
_HISTORY_TYPES = (
    "expense",
    "cc_charge",
    "bank_entry",
    "transfer",
    "manual",
    "invoice",
    "invoice_edit",
    "bill",
    "bill_edit",
    "payment",
    "bill_payment",
    "deposit",
    "sales_receipt",
)


@router.get("/history")
def history(
    request: Request,
    q: str | None = Query(None, max_length=200),
    account_id: int | None = Query(None, gt=0),
    start_date: date | None = None,
    end_date: date | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    _agent(request)
    query = db.query(Transaction).filter(Transaction.source_type.in_(_HISTORY_TYPES))
    if q and q.strip():
        term = q.strip()
        vendor_ids = db.query(Vendor.id).filter(
            Vendor.name.icontains(term, autoescape=True)
        )
        query = query.filter(
            or_(
                Transaction.description.icontains(term, autoescape=True),
                Transaction.vendor_id.in_(vendor_ids),
                (Transaction.source_type == "expense")
                & Transaction.source_id.in_(vendor_ids),
                Transaction.memo.icontains(term, autoescape=True),
                Transaction.reference.icontains(term, autoescape=True),
                Transaction.lines.any(
                    TransactionLine.description.icontains(term, autoescape=True)
                ),
            )
        )
    if account_id:
        query = query.filter(
            Transaction.lines.any(TransactionLine.account_id == account_id)
        )
    if start_date:
        query = query.filter(Transaction.date >= start_date)
    if end_date:
        query = query.filter(Transaction.date <= end_date)
    rows = (
        query.options(
            selectinload(Transaction.lines).selectinload(TransactionLine.account)
        )
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    voided = voided_transaction_ids(db, [row.id for row in rows])
    names = payees_for(db, rows)
    return {
        "skip": skip,
        "limit": limit,
        "entries": [
            {
                "id": row.id,
                "date": row.date,
                "source_type": row.source_type,
                "payee": names.get(row.id, ""),
                "description": row.description,
                "memo": row.memo,
                "reference": row.reference,
                "voided": row.id in voided or bool(row.replaced_by_id),
                "is_adjusting": row.is_adjusting,
                "lines": [
                    {
                        "account_id": line.account_id,
                        "account_name": line.account.name if line.account else None,
                        "account_active": bool(line.account and line.account.is_active),
                        "debit": str(line.debit),
                        "credit": str(line.credit),
                        "description": line.description,
                    }
                    for line in row.lines
                ],
            }
            for row in rows
        ],
    }


@router.get("/bank-accounts")
def bank_accounts(request: Request, db: Session = Depends(get_db)):
    _agent(request)
    return list_bank_accounts(db)


@router.get("/statement-lines")
def statement_lines(
    request: Request,
    bank_account_id: int = Query(..., gt=0),
    status: str | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    _agent(request)
    return list_bank_transactions(bank_account_id, status, skip, limit, db)


@router.get("/statement-lines/{line_id}/candidates")
def candidates(line_id: int, request: Request, db: Session = Depends(get_db)):
    _agent(request)
    return statement_candidates(line_id, "30", db)


@router.post("/statements", status_code=201)
def import_statement(
    data: ExtractedStatement, request: Request, db: Session = Depends(get_db)
):
    """Stage structured rows extracted by the agent; never post new GL entries.

    The normal bank import deduplicates and applies rules, but matching and
    new postings here wait for a person to approve.
    """
    principal = _agent(request)
    if _mode(db) == "disabled":
        raise HTTPException(403, "Direct agent posting is disabled.")
    if request.headers.get(request_keys.HEADER) != data.document_sha256:
        raise HTTPException(400, "Use the document SHA-256 as Idempotency-Key.")
    feed = (
        db.query(BankAccount)
        .filter_by(id=data.bank_account_id, is_active=True)
        .with_for_update()
        .first()
    )
    if not feed or not feed.account_id:
        raise HTTPException(404, "An active linked bank feed is required.")
    account = require_bank_account(db, feed.account_id)
    if not account.is_active:
        raise HTTPException(422, "The linked ledger account is inactive.")
    reservation = request_keys.reserve(
        db,
        request,
        f"{request_keys.AGENT_STATEMENT_PREFIX}{feed.id}",
        data.model_dump(exclude_unset=True),
        principal["label"],
    )
    if isinstance(reservation, JSONResponse):
        return reservation
    rows = [
        {
            "fitid": f"pdf:{data.document_sha256}:{line.row}",
            "date": line.date,
            "amount": line.amount,
            "payee": line.payee,
            "memo": line.memo,
            "check_number": line.check_number,
        }
        for line in data.lines
    ]
    with _one_commit(db):
        result = import_transactions(
            db, feed.id, rows, import_source="agent_pdf", match_existing=False
        )
    # Return the exact row IDs belonging to this PDF, not every unresolved
    # line on the feed. Cross-format duplicates have no newly staged row;
    # they must not be guessed or posted as new entries by the agent.
    staged = {
        row.import_id: row.id
        for row in db.query(BankTransaction)
        .filter(
            BankTransaction.bank_account_id == feed.id,
            BankTransaction.import_id.in_([row["fitid"] for row in rows]),
        )
        .all()
    }
    result["rows"] = [
        {
            "row": line.row,
            "statement_id": staged.get(row["fitid"]),
            "status": "staged" if row["fitid"] in staged else "skipped",
        }
        for line, row in zip(data.lines, rows)
    ]
    result["bank_account_id"] = feed.id
    result["document_sha256"] = data.document_sha256
    result["start_date"] = data.start_date.isoformat()
    result["end_date"] = data.end_date.isoformat()
    result["opening_balance"] = str(data.opening_balance)
    result["closing_balance"] = str(data.closing_balance)
    request_keys.finish(db, reservation, 201, result)
    log_event(
        db,
        "agent_statement_imports",
        reservation.row.id,
        "INSERT",
        new_values={
            "bank_account_id": feed.id,
            "document_sha256": data.document_sha256,
            "imported": result["imported"],
            "skipped": result["skipped"],
        },
    )
    db.commit()
    return JSONResponse(
        status_code=201, content=result, headers={request_keys.ECHO: reservation.key}
    )


@router.post("/statements/pdf", status_code=201)
def import_statement_pdf(
    request: Request,
    statement: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Stage agent-extracted rows with the actual PDF supplied for hashing.

    The agent performs text/OCR interpretation, not SlowBooks. Do not
    render or retain untrusted PDFs; verify their bytes against the claimed
    source digest before passing the data to the same staged-import path.
    """
    try:
        _agent(request)
        if _mode(db) == "disabled":
            raise HTTPException(403, "Direct agent posting is disabled.")
        try:
            data = ExtractedStatement.model_validate_json(statement)
        except ValidationError as exc:
            raise HTTPException(422, "Invalid or unreconciled statement JSON.") from exc
        if file.size is not None and file.size > MAX_PDF_BYTES:
            raise HTTPException(413, "PDF exceeds 20 MiB.")
        first = file.file.read(1024)
        if not first.startswith(b"%PDF-"):
            raise HTTPException(422, "A PDF file is required.")
        digest = hashlib.sha256(first)
        size = len(first)
        while chunk := file.file.read(64 * 1024):
            size += len(chunk)
            if size > MAX_PDF_BYTES:
                raise HTTPException(413, "PDF exceeds 20 MiB.")
            digest.update(chunk)
        if digest.hexdigest() != data.document_sha256:
            raise HTTPException(
                422, "PDF SHA-256 does not match the extracted statement."
            )
        return import_statement(data, request, db)
    finally:
        file.file.close()


@router.get("/statement-lines/{line_id}/suggestions")
def suggestions(line_id: int, request: Request, db: Session = Depends(get_db)):
    _agent(request)
    row = db.get(BankTransaction, line_id)
    if not row:
        raise HTTPException(404, "Statement line not found.")
    return category_evidence(db, row)
