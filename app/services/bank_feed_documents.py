"""A bank feed's statements and check images: listed, kept and shown.

Each is downloaded once. The bytes go into this company's stored files
encrypted under the key the saved passwords are (app/services/crypto.py),
which is kept outside the database: a backup restored on a machine that
does not have that key holds files nobody can read, and those are treated
as not kept, so the next sync brings them again.

Who reads them: a signed-in person whose role reads the bank register, at
the feed's own routes (app/routes/ledgersync.py). They show whole account
and routing numbers and signatures, so no API token reaches those routes
(app.main), an accountant's copy carries none (accountants_copy), and the
audit log has no snapshot of a row (audit._SKIP_TABLES).
"""

import hashlib
import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.models.bank_feed_documents import BankFeedCheckImage, BankFeedStatement
from app.models.banking import BankAccount, BankTransaction
from app.models.stored_files import KIND_BANK_STATEMENT, KIND_CHECK_IMAGE, StoredFile
from app.services import crypto, file_store
from app.services import ledgersync_service as ledgersync
from app.services.request_utils import content_disposition

logger = logging.getLogger(__name__)

FEED = "ledgersync"
# The most files one request brings. LedgerSync takes one call a second, so
# this is about a quarter of a minute; the answer says how many are still
# to come, and the page asks again until there are none.
PER_REQUEST = 15
# How far from a reconciliation's statement date a statement's own date may
# be and still be the one offered for it.
STATEMENT_NEAR_DAYS = 7

_EXTENSIONS = {
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/tiff": "tif",
}


def held(row) -> bool:
    """A copy is kept and this install can read it."""
    return bool(
        row.stored_file_id
        and row.sealed_sha256
        and crypto.is_readable(row.sealed_sha256)
    )


# ---- what the feed lists ---------------------------------------------------


def _known(db: Session, model, ids) -> dict:
    ids = list(ids)
    rows = {}
    for start in range(0, len(ids), 500):
        for row in db.query(model).filter(
            model.feed == FEED, model.external_id.in_(ids[start : start + 500])
        ):
            rows[row.external_id] = row
    return rows


def note_statements(db: Session, bank_account_id: int, account_id: str, listed) -> None:
    """A row for each statement the feed lists for this account."""
    known = _known(db, BankFeedStatement, [s["id"] for s in listed])
    for item in listed:
        row = known.get(item["id"])
        if row is None:
            row = BankFeedStatement(feed=FEED, external_id=item["id"])
            db.add(row)
        row.external_account_id = account_id
        row.bank_account_id = bank_account_id
        row.statement_date = item["date"]
    db.flush()


_IMAGE_FIELDS = (
    "check_number",
    "amount",
    "payee",
    "description",
    "transaction_date",
    "ocr_payee",
    "ocr_amount",
    "ocr_check_number",
    "ocr_bank_name",
    "ocr_check_date",
)


def note_images(db: Session, bank_account_id: int, account_id: str, listed) -> None:
    """A row for each image the feed lists for this account, with what the
    feed says of it now: a reading corrected there, or an image matched to
    another transaction, is kept as it now stands."""
    known = _known(db, BankFeedCheckImage, [c["id"] for c in listed])
    for item in listed:
        row = known.get(item["id"])
        if row is None:
            row = BankFeedCheckImage(feed=FEED, external_id=item["id"])
            db.add(row)
        row.external_account_id = account_id
        row.bank_account_id = bank_account_id
        row.external_transaction_id = item["transaction_id"]
        for field in _IMAGE_FIELDS:
            setattr(row, field, item[field])
    db.flush()


def relink(db: Session) -> None:
    """Each image on the statement line that carries the transaction the
    feed matched it to, and on none when there is no such line. The feed's
    own match is the only one made here."""
    wanted = {
        t
        for (t,) in db.query(BankFeedCheckImage.external_transaction_id)
        .filter(
            BankFeedCheckImage.feed == FEED,
            BankFeedCheckImage.external_transaction_id.isnot(None),
        )
        .distinct()
    }
    lines = {}
    if wanted:
        for line_id, import_id in db.query(
            BankTransaction.id, BankTransaction.import_id
        ).filter(BankTransaction.import_id.startswith(f"{FEED}:", autoescape=True)):
            transaction = import_id.rsplit(":", 1)[-1]
            if transaction in wanted:
                lines[transaction] = line_id
    for row in db.query(BankFeedCheckImage).filter(BankFeedCheckImage.feed == FEED):
        line = lines.get(row.external_transaction_id)
        if row.bank_transaction_id != line:
            row.bank_transaction_id = line
    db.flush()


def move_account(db: Session, account_id: str, bank_account_id: int) -> None:
    """The documents of a feed account now belong to this bank account: the
    person chose another one for it."""
    for model in (BankFeedStatement, BankFeedCheckImage):
        db.query(model).filter(
            model.feed == FEED, model.external_account_id == account_id
        ).update({model.bank_account_id: bank_account_id}, synchronize_session=False)


# ---- bringing the files ----------------------------------------------------


def _waiting(db: Session, model, accounts, order):
    if not accounts:
        return []
    rows = (
        db.query(model)
        .filter(
            model.feed == FEED,
            model.external_account_id.in_(sorted(accounts)),
            model.refused.is_(None),
        )
        .order_by(*order)
        .all()
    )
    return [row for row in rows if not held(row)]


def waiting(db: Session, accounts) -> list:
    """The documents of these feed accounts with no copy this install can
    read: statements first, the newest first, then images likewise."""
    return _waiting(
        db,
        BankFeedStatement,
        accounts,
        (BankFeedStatement.statement_date.desc(), BankFeedStatement.id.desc()),
    ) + _waiting(
        db,
        BankFeedCheckImage,
        accounts,
        (BankFeedCheckImage.transaction_date.desc(), BankFeedCheckImage.id.desc()),
    )


def _keep(db: Session, row, kind: str, content_type: str, data: bytes) -> None:
    """The file, encrypted, as this row's one copy. A copy that could not be
    read is replaced, bytes and all."""
    old = db.get(StoredFile, row.stored_file_id) if row.stored_file_id else None
    digest = hashlib.sha256(data).hexdigest()
    # the name says what kind of file it is and nothing of whose
    name = f"{kind.replace('_', '-')}.{_EXTENSIONS[content_type]}"
    stored = file_store.store(
        db, kind, crypto.encrypt_bytes(data), name, "application/octet-stream"
    )
    row.stored_file_id = stored.id
    row.content_type = content_type
    row.size = len(data)
    row.sealed_sha256 = crypto.encrypt_value(digest)
    row.refused = None
    row.fetched_at = datetime.now(timezone.utc)
    db.flush()
    if old is not None:
        db.delete(old)
        db.flush()


def _fetch_one(db: Session, token: str, row) -> None:
    if isinstance(row, BankFeedStatement):
        kind = KIND_BANK_STATEMENT
        content_type, data = ledgersync.download_statement(token, row.external_id)
    else:
        kind = KIND_CHECK_IMAGE
        content_type, data = ledgersync.download_check_image(
            token, row.external_account_id, row.external_id
        )
    _keep(db, row, kind, content_type, data)


def _said(row) -> str:
    """A document in a sentence, by what a person knows it by."""
    if isinstance(row, BankFeedStatement):
        when = f" of {row.statement_date.isoformat()}" if row.statement_date else ""
        return f"The statement{when}"
    when = f" of {row.transaction_date.isoformat()}" if row.transaction_date else ""
    return f"A check image{when}"


def fetch_waiting(db: Session, token: str, accounts, limit: int | None = None) -> dict:
    """Bring up to `limit` of the waiting files, each in a commit of its
    own, so one that fails loses none before it. Returns what was kept, how
    many are still to come, and a sentence for each that was not kept."""
    result = {
        "statements_kept": 0,
        "images_kept": 0,
        "remaining": 0,
        "refused": 0,
        "messages": [],
    }
    limit = PER_REQUEST if limit is None else limit
    queue = waiting(db, accounts)
    tried = 0
    for row in queue:
        if tried >= limit:
            break
        model = type(row)
        # held for the download on PostgreSQL, so another worker's sync
        # waits here and then finds the copy kept
        row = (
            db.query(model)
            .filter(model.id == row.id)
            .populate_existing()
            .with_for_update()
            .one()
        )
        if held(row) or row.refused:
            db.commit()
            continue
        tried += 1
        try:
            _fetch_one(db, token, row)
        except ledgersync.RefusedDocument as exc:
            row.refused = str(exc)[:200]
            db.commit()
            result["refused"] += 1
            result["messages"].append(
                f"{_said(row)} was not kept: what LedgerSync sent is {exc}."
            )
            continue
        except ledgersync.LedgerSyncError as exc:
            db.rollback()
            if exc.status == 404:
                # this one is gone there; the rest are asked for
                result["messages"].append(
                    f"{_said(row)} could not be brought in: LedgerSync no "
                    "longer has it."
                )
                continue
            # the connection itself: nothing more is asked for now
            result["messages"].append(str(exc))
            break
        db.commit()
        key = "statements_kept" if model is BankFeedStatement else "images_kept"
        result[key] += 1
    result["remaining"] = len(waiting(db, accounts))
    return result


def summary(result: dict) -> str:
    """What a pass brought, in one sentence: "36 check images kept, 120
    more on the next sync"."""

    def count(n, one, many):
        return f"{n} {one if n == 1 else many}"

    kept = []
    if result["statements_kept"]:
        kept.append(count(result["statements_kept"], "statement", "statements"))
    if result["images_kept"]:
        kept.append(count(result["images_kept"], "check image", "check images"))
    parts = [" and ".join(kept) + " kept"] if kept else []
    if result["remaining"]:
        parts.append(f"{result['remaining']} more on the next sync")
    return ", ".join(parts)


# ---- reading them ----------------------------------------------------------


def _file(db: Session, row, kind: str) -> bytes | None:
    """The file as it was downloaded, or None: no copy, one this install
    cannot decrypt, or one that is not what was kept."""
    if row is None or not row.stored_file_id or not row.sealed_sha256:
        return None
    stored = (
        db.query(StoredFile.data)
        .filter(StoredFile.id == row.stored_file_id, StoredFile.kind == kind)
        .scalar()
    )
    data = crypto.decrypt_bytes(stored)
    if data is None or not crypto.is_readable(row.sealed_sha256):
        return None
    if hashlib.sha256(data).hexdigest() != crypto.decrypt_value(row.sealed_sha256):
        return None
    return data


UNREADABLE_HERE = (
    "This file cannot be opened on this computer: it was kept under an "
    "encryption key this installation does not have. The next LedgerSync "
    "sync brings it in again."
)


def file_response(db: Session, row, kind: str, name: str) -> Response:
    """The file, as a download that is never a page and never cached. Its
    type is the one our own reading of its bytes found, checked again."""
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    data = _file(db, row, kind)
    if data is None:
        raise HTTPException(
            status_code=404,
            detail=UNREADABLE_HERE if row.stored_file_id else "Not brought in yet.",
        )
    content_type = ledgersync.file_type(data)
    allowed = (
        (ledgersync.PDF,) if kind == KIND_BANK_STATEMENT else ledgersync.IMAGE_TYPES
    )
    if content_type not in allowed:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Content-Disposition": content_disposition(
                f"{name}.{_EXTENSIONS[content_type]}", "attachment"
            ),
            "Content-Security-Policy": file_store.SERVED_FILE_CSP,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


def _register_feeds(db: Session, ledger_account_id: int):
    """The bank feed records of one register (a chart account)."""
    return [
        feed_id
        for (feed_id,) in db.query(BankAccount.id).filter(
            BankAccount.account_id == ledger_account_id
        )
    ]


def statement_rows(db: Session, ledger_account_id: int) -> list[BankFeedStatement]:
    feeds = _register_feeds(db, ledger_account_id)
    if not feeds:
        return []
    rows = (
        db.query(BankFeedStatement)
        .filter(BankFeedStatement.bank_account_id.in_(feeds))
        .order_by(BankFeedStatement.statement_date.desc(), BankFeedStatement.id.desc())
        .all()
    )
    return [row for row in rows if held(row)]


def statement_json(row: BankFeedStatement) -> dict:
    return {
        "id": row.id,
        "statement_date": row.statement_date.isoformat() if row.statement_date else "",
        "content_type": row.content_type,
        "size": row.size,
    }


def statement_near(db: Session, ledger_account_id: int, day: date):
    """The kept statement dated nearest `day`, within STATEMENT_NEAR_DAYS."""
    reach = timedelta(days=STATEMENT_NEAR_DAYS)
    near = [
        row
        for row in statement_rows(db, ledger_account_id)
        if row.statement_date and abs(row.statement_date - day) <= reach
    ]
    return min(near, key=lambda r: abs(r.statement_date - day), default=None)


def _line_of(db: Session, rows) -> dict:
    """{image id: its statement line} for the images whose line still is
    the transaction the feed matched them to. A line deleted since, or its
    id given to another line, is no longer theirs."""
    ids = {r.bank_transaction_id for r in rows if r.bank_transaction_id}
    lines = {}
    if ids:
        for line in db.query(BankTransaction).filter(BankTransaction.id.in_(ids)):
            lines[line.id] = line
    out = {}
    for row in rows:
        line = lines.get(row.bank_transaction_id)
        if (
            line is not None
            and row.external_transaction_id
            and (line.import_id or "").startswith(f"{FEED}:")
            and line.import_id.rsplit(":", 1)[-1] == row.external_transaction_id
        ):
            out[row.id] = line
    return out


def image_json(row: BankFeedCheckImage) -> dict:
    def money(value):
        return None if value is None else f"{value:.2f}"

    def day(value):
        return value.isoformat() if value else ""

    return {
        "id": row.id,
        "content_type": row.content_type,
        "size": row.size,
        "check_number": row.check_number or "",
        "amount": money(row.amount),
        "payee": row.payee or "",
        "description": row.description or "",
        "transaction_date": day(row.transaction_date),
        "read_from_image": {
            "payee": row.ocr_payee or "",
            "amount": money(row.ocr_amount),
            "check_number": row.ocr_check_number or "",
            "bank_name": row.ocr_bank_name or "",
            "check_date": day(row.ocr_check_date),
        },
    }


def images_of_register(db: Session, ledger_account_id: int) -> dict:
    """The kept images to do with one register: those on a statement line
    (by the line, and by the entry the line was matched to or added as) and
    those of its bank account that are on none."""
    feeds = _register_feeds(db, ledger_account_id)
    if not feeds:
        return {"lines": {}, "entries": {}, "unmatched": []}
    on_lines = (
        db.query(BankFeedCheckImage)
        .join(
            BankTransaction,
            BankTransaction.id == BankFeedCheckImage.bank_transaction_id,
        )
        .filter(BankTransaction.bank_account_id.in_(feeds))
        .all()
    )
    own = (
        db.query(BankFeedCheckImage)
        .filter(BankFeedCheckImage.bank_account_id.in_(feeds))
        .all()
    )
    rows = {r.id: r for r in on_lines + own}
    rows = {k: r for k, r in rows.items() if held(r)}
    line_of = _line_of(db, list(rows.values()))
    order = sorted(
        rows.values(),
        key=lambda r: (r.transaction_date or date.min, r.id),
        reverse=True,
    )
    lines, entries, unmatched = {}, {}, []
    for row in order:
        line = line_of.get(row.id)
        if line is None:
            if row.bank_account_id in feeds:
                unmatched.append(image_json(row))
            continue
        if line.bank_account_id not in feeds:
            continue  # shown on its line's own register
        shown = image_json(row)
        lines.setdefault(str(line.id), []).append(shown)
        if line.transaction_id:
            entries.setdefault(str(line.transaction_id), []).append(shown)
    return {"lines": lines, "entries": entries, "unmatched": unmatched}
