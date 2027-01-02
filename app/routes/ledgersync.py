"""Connect a LedgerSync feed to the company's bank review queue.

Connecting, mapping and disconnecting are an administrator's (app.main's
_ADMIN_WRITE_PREFIXES); a bookkeeper refreshes and syncs, as with Mercury.
Asking LedgerSync for a sign-in link (add a bank, fix a connection) is an
administrator's too, and so no API token's.

Statements and check images (everything under /documents) are read by a
signed-in person whose role reads the bank register, and by no API token:
app.main refuses a token the whole of it.
"""

import json
import logging
import re
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import SecretStr
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.bank_feed_documents import BankFeedCheckImage, BankFeedStatement
from app.models.banking import BankAccount, BankTransaction
from app.models.stored_files import KIND_BANK_STATEMENT, KIND_CHECK_IMAGE
from app.schemas.common import StrictModel
from app.services import bank_feed_documents as documents
from app.services import ledgersync_service as ledgersync
from app.services.bank_posting import feed_for_ledger_account
from app.services.currency import home_currency
from app.services.ofx_import import import_transactions
from app.services.settings_service import get_setting_raw, set_setting

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ledgersync", tags=["ledgersync"])


class ConnectRequest(StrictModel):
    setup_token: SecretStr


class MappingRequest(StrictModel):
    mapping: dict[str, int] = {}
    # LedgerSync account -> a bank (for a credit card, a credit card)
    # account in the chart: its bank feed record is used, or made when it has none (bank_posting.feed_for_ledger_account).
    ledger_mapping: Optional[dict[str, int]] = None


class SyncRequest(StrictModel):
    since: date


def _setting(db, key, default):
    return get_setting_raw(db, f"ledgersync_{key}") or default


def _token(db):
    token = _setting(db, "client_token", "")
    if not token:
        raise HTTPException(400, "LedgerSync is not connected")
    return token


def _mapping(db):
    try:
        data = json.loads(_setting(db, "account_map", "{}"))
        return {str(k): int(v) for k, v in data.items()}
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Save the LedgerSync account mapping again")


def _document_map(db):
    """{LedgerSync account: bank feed record} for the accounts whose
    statements and check images a person chose a bank account for."""
    try:
        data = json.loads(_setting(db, "document_map", "{}"))
        return {str(k): int(v) for k, v in data.items()}
    except (ValueError, TypeError, AttributeError):
        return {}


def _has_documents(account) -> bool:
    """A statements-and-images account: no transactions come from it."""
    return (
        bool(account.get("documents"))
        or account.get("source", "").upper() == ledgersync.NO_TRANSACTIONS_SOURCE
    )


# Words any bank's name can have: two names sharing only these say nothing.
_ANY_BANK_WORDS = frozenset(
    "bank banks the of and na national federal savings credit union trust "
    "financial personal business".split()
)


def _bank_words(name: str) -> tuple[str, set]:
    """A bank's name without its "(Statements & Images)" ending, run together,
    and the words that tell it from another bank's."""
    words = re.findall(r"[a-z0-9]+", re.sub(r"\([^)]*\)", " ", name.casefold()))
    return "".join(words), {w for w in words if len(w) > 1} - _ANY_BANK_WORDS


def _same_bank(one: str, other: str) -> bool:
    """Whether two connections name one bank. LedgerSync names a statements
    and images connection with an ending that varies, "(Statements & Images)",
    "(Statements)", "(Images)", and at some banks with other words than the
    transactions connection has, so the names are compared loosely: the same
    once the ending is off, or a telling word in common."""
    (a, a_words), (b, b_words) = _bank_words(one), _bank_words(other)
    return bool(a) and (a == b or bool(a_words & b_words))


def _document_suggestions(accounts, mapping, linked) -> dict:
    """{statements-and-images account: bank feed record} where one of the
    accounts that import is at the same bank and ends in the same four
    digits. The type is not compared: LedgerSync gives every statements and
    images account the type "other". It has no field that says two of its
    accounts are one bank account, so this is offered and never applied."""
    out = {}
    for account in accounts:
        if not _has_documents(account) or account["id"] in linked:
            continue
        if not account.get("bank") or not account.get("last_four"):
            continue
        same = {
            mapping[other["id"]]
            for other in accounts
            if other["id"] in mapping and not _has_documents(other)
            # a card's own statements come with it; these are a bank account's
            and ledgersync.register_kind(other) == "bank"
            and other.get("last_four") == account["last_four"]
            and _same_bank(other.get("bank", ""), account["bank"])
        }
        if len(same) == 1:
            out[account["id"]] = same.pop()
    return out


def _marks(db):
    """For each account, where its last complete sync stood: the id that
    was first in LedgerSync's list, and the start date that sync read from."""
    try:
        data = json.loads(_setting(db, "sync_marks", "{}"))
        return {
            str(k): {"first": str(v["first"]), "since": date.fromisoformat(v["since"])}
            for k, v in data.items()
        }
    except (ValueError, TypeError, KeyError, AttributeError):
        return {}  # the next sync reads every page


def _save_marks(db, marks):
    set_setting(
        db,
        "ledgersync_sync_marks",
        json.dumps(
            {
                k: {"first": v["first"], "since": v["since"].isoformat()}
                for k, v in marks.items()
            }
        ),
    )


def _replaced_after(db, mapping):
    """{LedgerSync account: date} for each one mapped to a bank account that
    already holds LedgerSync transactions from another account. LedgerSync
    gives an account removed and added again new ids throughout, so its old
    transactions would come in a second time: only what is dated after the
    last one already there is imported."""
    out = {}
    for ledgersync_id, bank_id in mapping.items():
        last = (
            db.query(func.max(BankTransaction.date))
            .filter(
                BankTransaction.bank_account_id == bank_id,
                BankTransaction.import_id.startswith("ledgersync:", autoescape=True),
                ~BankTransaction.import_id.startswith(
                    f"ledgersync:{ledgersync_id}:", autoescape=True
                ),
            )
            .scalar()
        )
        if last:
            out[ledgersync_id] = last
    return out


def _accounts(db, mapping):
    """The accounts last read. One LedgerSync no longer reports is kept, and
    marked gone, for as long as it is mapped."""
    cached = json.loads(_setting(db, "accounts_cache", "[]"))
    kept = set(mapping) | set(_document_map(db))
    for account in cached:  # a list kept by a version before this one
        account.setdefault("documents", _has_documents(account))
        # ...which may not have imported a type this one does (credit cards)
        account["importable"] = ledgersync.importable(account)
    return [a for a in cached if not a.get("gone") or a["id"] in kept]


def _with_gone(db, accounts, mapping):
    """The accounts just read, plus each mapped one that is not among them."""
    present = {a["id"] for a in accounts}
    kept = set(mapping) | set(_document_map(db))
    return accounts + [
        {**a, "gone": True}
        for a in _accounts(db, mapping)
        if a["id"] in kept and a["id"] not in present
    ]


def _mapped_connections(accounts, mapping):
    return {
        a["connection_id"]
        for a in accounts
        if a["id"] in mapping and a["connection_id"] and not a.get("gone")
    }


def _notices(token, accounts, mapping):
    """What the person has to do for a mapped account to keep updating, or
    LedgerSync's own sentence when the whole connection is off; and what
    each bank that answered needs just now ({connection: repair_state})."""
    try:
        connections = ledgersync.read_connections(
            token, _mapped_connections(accounts, mapping)
        )
    except ledgersync.LedgerSyncError as exc:
        return [str(exc)], {}
    return (
        ledgersync.sign_in_notices(connections),
        {k: ledgersync.repair_state(v) for k, v in connections.items()},
    )


def _banks(accounts, now=None):
    """The banks that need something, one row a connection: its sentence,
    and `repair`, which is "fix" where a new sign-in repairs it (the page
    then offers Fix this connection). From what the last Refresh read of
    each bank; `now` ({connection: repair_state}) is what was read of some
    of them this moment, and says it instead."""
    out = {}
    for account in accounts:
        connection_id = account.get("connection_id")
        if not connection_id or account.get("gone") or connection_id in out:
            continue
        state = (now or {}).get(connection_id, account.get("repair") or "")
        out[connection_id] = state and {
            "connection_id": connection_id,
            "bank": account.get("bank") or "",
            "repair": state,
            "text": ledgersync.repair_text(state, account.get("bank") or ""),
        }
    return [bank for bank in out.values() if bank]


def _name_banks(token, accounts, mapping):
    """Puts each account's bank beside it, so two accounts with one name can
    be told apart, and returns the lines `_notices` would. Each bank is asked
    about once: those of the accounts that can be imported or are mapped. A
    bank that cannot be read leaves its accounts without one."""
    mapped = _mapped_connections(accounts, mapping)
    wanted = mapped | {
        a["connection_id"]
        for a in accounts
        if (a["importable"] or _has_documents(a))
        and a["connection_id"]
        and not a.get("gone")
    }
    try:
        connections = ledgersync.read_connections(token, wanted)
    except ledgersync.LedgerSyncError as exc:
        return [str(exc)]
    for account in accounts:
        found = connections.get(account["connection_id"])
        if found and ledgersync.bank_name(found):
            account["bank"] = ledgersync.bank_name(found)
        if found:
            # what the bank needs (Fix this connection); nothing when well
            account.pop("repair", None)
            if ledgersync.repair_state(found):
                account["repair"] = ledgersync.repair_state(found)
    return ledgersync.sign_in_notices(
        {k: v for k, v in connections.items() if k in mapped}
    )


def _keep_banks(db, accounts):
    """A sync reads the accounts and not their banks: each keeps the bank
    read when the list was last refreshed, and what that bank needed."""
    cached = json.loads(_setting(db, "accounts_cache", "[]"))
    for key in ("bank", "repair"):
        known = {
            a["connection_id"]: a[key]
            for a in cached
            if a.get(key) and a.get("connection_id")
        }
        for account in accounts:
            if not account.get(key) and account.get("connection_id") in known:
                account[key] = known[account["connection_id"]]
    return accounts


def _bank_register(db, bank_id, kinds=("bank",)):
    """The bank feed record, when it is an active one of a bank account (or
    of an account of one of `kinds`)."""
    bank = db.get(BankAccount, bank_id)
    if (
        not bank
        or not bank.is_active
        or not bank.account
        or not bank.account.is_active
        or bank.account.bank_kind not in kinds
    ):
        raise HTTPException(
            400, "Choose an active bank feed linked to a bank ledger account"
        )
    return bank


def _register_for(db, account, bank_id):
    """The bank feed record a LedgerSync account imports into. LedgerSync
    says what the account is, so a credit card goes to a credit card account
    in the books and a checking or savings account to a bank account."""
    bank = _bank_register(db, bank_id, kinds=("bank", "credit_card"))
    wanted = ledgersync.register_kind(account)
    if bank.account.bank_kind != wanted:
        if wanted == "credit_card":
            raise HTTPException(
                400,
                f"{account['name']} is a credit card at LedgerSync, and "
                f"{bank.account.name} is a bank account. Choose a credit-card "
                "account for it.",
            )
        raise HTTPException(
            400,
            f"{account['name']} is a checking or savings account at LedgerSync, "
            f"and {bank.account.name} is a credit-card account. Choose a bank "
            "account for it.",
        )
    return bank


def _validate_mapping(db, mapping, accounts):
    if home_currency(db) != "USD":
        raise HTTPException(400, "The LedgerSync feed requires USD company books")
    known = {a["id"]: a for a in accounts}
    registers = set()
    for ledgersync_id, bank_id in mapping.items():
        account = known.get(ledgersync_id)
        if account is None:
            raise HTTPException(
                400,
                "A mapped LedgerSync account is unavailable. Refresh accounts and check the mapping.",
            )
        if not account["importable"]:
            raise HTTPException(
                400,
                f"{account['name']} is not imported in this version. Only US dollar checking, savings and credit card accounts are.",
            )
        bank = _register_for(db, account, bank_id)
        # two feed records on one chart account are one register (#819)
        if bank.account_id in registers:
            raise HTTPException(
                400, "Map each LedgerSync account to a separate bank account"
            )
        registers.add(bank.account_id)
        other = (
            db.query(BankTransaction.id)
            .filter(
                BankTransaction.import_id.startswith(
                    f"ledgersync:{ledgersync_id}:", autoescape=True
                ),
                BankTransaction.bank_account_id != bank_id,
            )
            .first()
        )
        if other:
            raise HTTPException(
                400,
                "This LedgerSync account has imports in another bank feed. Keep its original mapping to avoid duplicate entries.",
            )


@router.get("/status")
def status(check: bool = False, db: Session = Depends(get_db)):
    """The feed as last read. `check` also asks LedgerSync whether a bank
    behind a mapped account needs a new sign-in; the page asks once it is
    drawn, so a slow answer never holds it up."""
    mapping = _mapping(db)
    accounts = _accounts(db, mapping)
    token = _setting(db, "client_token", "")
    linked = _document_map(db)
    notices, now = _notices(token, accounts, mapping) if check and token else ([], {})
    return {
        "banks": _banks(accounts, now),
        "document_map": linked,
        "document_suggestions": _document_suggestions(accounts, mapping, linked),
        "connected": bool(token),
        "client_name": _setting(db, "client_name", ""),
        "accounts": accounts,
        "account_map": mapping,
        "last_sync": _setting(db, "last_sync", ""),
        "since": _setting(db, "since", date.today().replace(day=1).isoformat()),
        "replaced_after": {
            k: v.isoformat() for k, v in _replaced_after(db, mapping).items()
        },
        "notices": notices,
    }


@router.post("/connect")
def connect(payload: ConnectRequest, db: Session = Depends(get_db)):
    # checked first: a setup token works once, and is not spent on a refusal
    if _setting(db, "client_token", ""):
        raise HTTPException(
            400, "LedgerSync is already connected. Disconnect it before connecting."
        )
    setup_token = payload.setup_token.get_secret_value().strip()
    if not ledgersync.usable_token(setup_token):
        raise HTTPException(400, "Enter the setup token from LedgerSync")
    mapping = _mapping(db)
    try:
        client = ledgersync.trade_setup_token(setup_token)
    except ledgersync.LedgerSyncError as exc:
        raise HTTPException(400, str(exc))
    # The setup token is spent: keep what it bought before anything else can
    # fail. The accounts can be read again.
    set_setting(db, "ledgersync_client_token", client["token"])
    set_setting(db, "ledgersync_client_id", client["client_id"])
    set_setting(db, "ledgersync_client_name", client["client_name"])
    db.commit()
    try:
        accounts = ledgersync.fetch_accounts(client["token"])
    except ledgersync.LedgerSyncError as exc:
        return {
            "connected": True,
            "accounts": [],
            "warning": f"Connected, but the accounts could not be read yet. {exc} "
            "Choose Refresh accounts to read them.",
        }
    # a mapping left from before stays for the accounts this client has
    ids = {a["id"] for a in accounts}
    mapping = {k: v for k, v in mapping.items() if k in ids}
    _name_banks(client["token"], accounts, mapping)
    set_setting(db, "ledgersync_accounts_cache", json.dumps(accounts))
    set_setting(db, "ledgersync_account_map", json.dumps(mapping))
    db.commit()
    return {"connected": True, "accounts": accounts, "warning": ""}


@router.post("/refresh")
def refresh(db: Session = Depends(get_db)):
    token, mapping = _token(db), _mapping(db)
    try:
        accounts = ledgersync.fetch_accounts(token)
    except ledgersync.LedgerSyncError as exc:
        raise HTTPException(502, str(exc))
    accounts = _keep_banks(db, _with_gone(db, accounts, mapping))
    notices = _name_banks(token, accounts, mapping)
    set_setting(db, "ledgersync_accounts_cache", json.dumps(accounts))
    db.commit()
    return {"accounts": accounts, "notices": notices, "banks": _banks(accounts)}


def _link_answer(link: dict, **more) -> JSONResponse:
    """A sign-in link on its way to the page that opens it: the address and
    nothing else of LedgerSync's answer, and no copy of it kept by a browser
    or by anything between. Nothing here writes it down: no setting, no
    audit row, no log line."""
    return JSONResponse(
        {"url": link["url"], **more},
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


@router.post("/bank-link")
def bank_link(db: Session = Depends(get_db)):
    """The address of LedgerSync's page for adding a bank, asked for anew
    each time. The page opens it in the person's browser; the accounts are
    read again with Refresh accounts when the person is back."""
    token = _token(db)
    try:
        return _link_answer(ledgersync.bank_link(token))
    except ledgersync.LedgerSyncError as exc:
        raise HTTPException(502, str(exc))


@router.post("/connections/{connection_id}/fix-link")
def fix_link(connection_id: str, db: Session = Depends(get_db)):
    """The address of LedgerSync's page for signing in to one bank again,
    asked for anew each time. `moved` says the repair will bring the bank
    back as new accounts (ledgersync_service.fix_link), which the page says
    before it opens the address."""
    token = _token(db)
    known = {
        a.get("connection_id")
        for a in _accounts(db, _mapping(db))
        if a.get("connection_id") and not a.get("gone")
    }
    if connection_id not in known:
        raise HTTPException(
            404, "That bank is not on the list. Refresh accounts and try again."
        )
    try:
        link = ledgersync.fix_link(token, connection_id)
    except ledgersync.LedgerSyncError as exc:
        raise HTTPException(502, str(exc))
    return _link_answer(link, moved=link["moved"])


@router.post("/map")
def save_mapping(payload: MappingRequest, db: Session = Depends(get_db)):
    _token(db)
    accounts = _accounts(db, _mapping(db))
    mapping = {k: v for k, v in payload.mapping.items() if v}
    for k, ledger_account_id in (payload.ledger_mapping or {}).items():
        if not ledger_account_id:
            mapping.pop(k, None)
            continue
        # which kind each one takes is _validate_mapping's to say
        feed = feed_for_ledger_account(db, ledger_account_id)
        mapping[k] = feed.id
    _validate_mapping(db, mapping, accounts)
    set_setting(db, "ledgersync_account_map", json.dumps(mapping))
    # an account no longer imported starts over if it is chosen again
    _save_marks(db, {k: v for k, v in _marks(db).items() if k in mapping})
    db.commit()
    return {"account_map": mapping}


@router.post("/sync")
def sync(payload: SyncRequest, db: Session = Depends(get_db)):
    token, mapping = _token(db), _mapping(db)
    if not mapping and not _document_map(db):
        raise HTTPException(400, "Map at least one LedgerSync account first")
    if payload.since > date.today():
        raise HTTPException(400, "Choose a start date on or before today")
    if not mapping:
        # only statements and check images are brought
        try:
            accounts = _keep_banks(
                db, _with_gone(db, ledgersync.fetch_accounts(token), mapping)
            )
        except ledgersync.LedgerSyncError as exc:
            raise HTTPException(502, str(exc))
        set_setting(db, "ledgersync_accounts_cache", json.dumps(accounts))
        db.commit()
        return {
            "imported": 0,
            "skipped": 0,
            "matched": 0,
            "warnings": [],
            "documents": _bring_documents(db, token, accounts, mapping),
        }
    prepared, warnings, firsts = {}, [], {}
    marks, today = _marks(db), date.today()
    try:
        accounts = _keep_banks(
            db, _with_gone(db, ledgersync.fetch_accounts(token), mapping)
        )
        by_id = {a["id"]: a for a in accounts}
        # One account that cannot be read does not hold up the others.
        ready = {}
        for ledgersync_id, bank_id in mapping.items():
            account = by_id.get(ledgersync_id)
            if account is None or account.get("gone") or not account["importable"]:
                name = account["name"] if account else "A mapped account"
                warnings.append(
                    f"{name} can no longer be read from LedgerSync, so nothing was imported for it. Check its bank at LedgerSync, or set it to not imported."
                )
            else:
                ready[ledgersync_id] = bank_id
        _validate_mapping(db, ready, accounts)
        # Finish every network read before importing any rows.
        floors = _replaced_after(db, ready)
        for ledgersync_id, bank_id in ready.items():
            # every page, unless the last complete sync read this far back
            mark = marks.get(ledgersync_id)
            covered = bool(mark) and mark["since"] <= payload.since
            txns = ledgersync.fetch_transactions(
                token, ledgersync_id, today, mark["first"] if covered else ""
            )
            try:
                rows = ledgersync.to_import_rows(txns, ledgersync_id)
            except ledgersync.UnreadableTransaction as exc:
                warnings.append(
                    f"{by_id[ledgersync_id]['name']}: {exc} Nothing was imported for this account."
                )
                continue
            # no dates are asked for: the start date is applied here
            start, after = payload.since, floors.get(ledgersync_id)
            prepared[bank_id] = [
                r
                for r in rows
                if r["date"] >= start and (after is None or r["date"] > after)
            ]
            if txns:
                firsts[ledgersync_id] = {
                    "first": txns[0]["id"],
                    "since": mark["since"] if covered else payload.since,
                }
    except ledgersync.LedgerSyncError as exc:
        raise HTTPException(502, str(exc))
    if not prepared:
        raise HTTPException(502, " ".join(warnings))
    result = {"imported": 0, "skipped": 0, "matched": 0}
    for bank_id, rows in prepared.items():
        # Serialize import dedup for this feed across PostgreSQL workers.
        db.query(BankAccount).filter(BankAccount.id == bank_id).with_for_update().one()
        imported = import_transactions(db, bank_id, rows, import_source="ledgersync")
        for key in result:
            result[key] += imported[key]
    set_setting(db, "ledgersync_accounts_cache", json.dumps(accounts))
    set_setting(db, "ledgersync_since", payload.since.isoformat())
    _save_marks(db, {**marks, **firsts})
    if not warnings:  # "last successful sync"
        set_setting(
            db,
            "ledgersync_last_sync",
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
    db.commit()
    # The transactions are in. Statements and check images come after, and
    # nothing that goes wrong with one of them takes those back.
    brought = _bring_documents(db, token, accounts, mapping)
    return {**result, "warnings": warnings, "documents": brought}


def _document_accounts(db, accounts, mapping) -> dict:
    """{LedgerSync account: bank feed record} for every account whose
    documents are brought: a statements-and-images account a person chose a
    bank account for, and an account that imports, for the statements its
    own bank feed lists (it has no images)."""
    present = {a["id"] for a in accounts if not a.get("gone")}
    linked = {
        k: v
        for k, v in _document_map(db).items()
        if k in present and db.get(BankAccount, v) is not None
    }
    return {**{k: v for k, v in mapping.items() if k in present}, **linked}


def _list_documents(db, token, accounts, mapping, messages) -> bool:
    """A row for each statement and image LedgerSync now lists, and each
    image on the line of the transaction it is matched to there. False when
    the connection itself failed, so nothing more is asked of it."""
    by_id = {a["id"]: a for a in accounts}
    for account_id, bank_id in _document_accounts(db, accounts, mapping).items():
        name = by_id[account_id]["name"]
        try:
            documents.note_statements(
                db, bank_id, account_id, ledgersync.fetch_statements(token, account_id)
            )
            if _has_documents(by_id[account_id]):
                documents.note_images(
                    db, bank_id, account_id, ledgersync.fetch_checks(token, account_id)
                )
            db.commit()
        except ledgersync.LedgerSyncError as exc:
            db.rollback()
            if exc.status not in (0, 404):
                messages.append(str(exc))
                return False
            messages.append(
                f"{name}: its statements and check images could not be listed. {exc}"
            )
    documents.relink(db)
    db.commit()
    return True


def _bring_documents(db, token, accounts, mapping, listing=True) -> dict:
    """What a sync does after the transactions: list, match, and bring the
    first of the files not yet kept. Never raises: what went wrong is in
    `messages`, and the transactions and the token stay as they are."""
    messages = []
    wanted = _document_accounts(db, accounts, mapping)
    try:
        if listing and not _list_documents(db, token, accounts, mapping, messages):
            brought = documents.fetch_waiting(db, token, wanted, limit=0)
        else:
            brought = documents.fetch_waiting(db, token, wanted)
    except Exception:
        db.rollback()
        logger.exception("LedgerSync statements and check images failed")
        return {
            "statements_kept": 0,
            "images_kept": 0,
            "remaining": 0,
            "refused": 0,
            "messages": [
                "The statements and check images could not be brought in this "
                "time. The next sync tries again."
            ],
            "summary": "",
        }
    brought["messages"] = messages + brought["messages"]
    brought["summary"] = documents.summary(brought)
    return brought


@router.post("/disconnect")
def disconnect(db: Session = Depends(get_db)):
    """End the token at LedgerSync, then forget it here whatever the answer."""
    token, warning = _setting(db, "client_token", ""), ""
    if token:
        try:
            ledgersync.end_token(token)
        except ledgersync.LedgerSyncError:
            warning = (
                "LedgerSync did not confirm the disconnection, so the token may "
                "still be active there. You can remove it at LedgerSync."
            )
    for key, value in {
        "client_token": "",
        "client_id": "",
        "client_name": "",
        "accounts_cache": "[]",
        "account_map": "{}",
        "last_sync": "",
        "since": "",
        "sync_marks": "{}",
        # the statements and check images already kept stay, like the lines
        "document_map": "{}",
    }.items():
        set_setting(db, f"ledgersync_{key}", value)
    db.commit()
    return {"connected": False, "warning": warning}


# ---- statements and check images --------------------------------------------


class DocumentLinkRequest(StrictModel):
    # statements-and-images account -> a bank feed record, or (ledger_mapping)
    # a bank account in the chart, as the mapping above takes them
    mapping: dict[str, int] = {}
    ledger_mapping: Optional[dict[str, int]] = None


@router.post("/documents/link")
def link_documents(payload: DocumentLinkRequest, db: Session = Depends(get_db)):
    """Which bank account each statements-and-images account belongs to. A
    person's choice: nothing here is worked out for them."""
    _token(db)
    accounts = {a["id"]: a for a in _accounts(db, _mapping(db))}
    linked = {k: v for k, v in payload.mapping.items() if v}
    for k, ledger_account_id in (payload.ledger_mapping or {}).items():
        if not ledger_account_id:
            linked.pop(k, None)
            continue
        linked[k] = feed_for_ledger_account(db, ledger_account_id, kinds=("bank",)).id
    for account_id, bank_id in linked.items():
        account = accounts.get(account_id)
        if account is None or account.get("gone"):
            raise HTTPException(
                400,
                "A LedgerSync account chosen here is unavailable. Refresh accounts and choose again.",
            )
        if not _has_documents(account):
            raise HTTPException(
                400,
                f"{account['name']} brings transactions: choose where it imports instead.",
            )
        _bank_register(db, bank_id)
    before = _document_map(db)
    for account_id, bank_id in linked.items():
        if before.get(account_id) != bank_id:
            documents.move_account(db, account_id, bank_id)
    set_setting(db, "ledgersync_document_map", json.dumps(linked))
    db.commit()
    return {"document_map": linked}


@router.post("/documents/fetch")
def fetch_documents(db: Session = Depends(get_db)):
    """More of the files a sync listed and has not brought yet: the page
    asks until none are left, so no one request runs long."""
    token, mapping = _token(db), _mapping(db)
    accounts = _accounts(db, mapping)
    return _bring_documents(db, token, accounts, mapping, listing=False)


@router.get("/documents/register")
def register_documents(account_id: int, db: Session = Depends(get_db)):
    """What is kept for one bank account (by its chart account): its
    statements, the newest first, and its check and deposit images by
    statement line, by the entry a line became, and the ones LedgerSync has
    matched to no line here."""
    rows = documents.statement_rows(db, account_id)
    return {
        "statements": [documents.statement_json(r) for r in rows],
        **documents.images_of_register(db, account_id),
    }


@router.get("/documents/statements")
def statement_for(account_id: int, near: date, db: Session = Depends(get_db)):
    """The statement kept for a reconciliation of one bank account (by its
    chart account) whose statement is dated `near`, when there is one."""
    row = documents.statement_near(db, account_id, near)
    return {"statements": [documents.statement_json(row)] if row else []}


@router.get("/documents/statements/{statement_id}/file")
def statement_file(statement_id: int, db: Session = Depends(get_db)):
    row = db.get(BankFeedStatement, statement_id)
    when = row.statement_date.isoformat() if row and row.statement_date else "undated"
    return documents.file_response(db, row, KIND_BANK_STATEMENT, f"statement-{when}")


@router.get("/documents/images/{image_id}/file")
def image_file(image_id: int, db: Session = Depends(get_db)):
    row = db.get(BankFeedCheckImage, image_id)
    return documents.file_response(db, row, KIND_CHECK_IMAGE, "check-image")
