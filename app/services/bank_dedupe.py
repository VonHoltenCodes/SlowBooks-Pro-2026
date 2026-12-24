"""A statement line is the same line whatever file it came in (#705).

A month imported as CSV and then as OFX (or the other way round, or from
a bank feed) used to land twice: OFX lines were deduplicated by FITID and
CSV lines by a key made from the CSV's own row, so neither format saw the
other's lines. Here a line already on the account is recognised by its
date, amount and normalised description, as well as by its id (an OFX
FITID, a feed's transaction id, a CSV row key).

Two lines that are otherwise identical in one file (two same-day $5
charges at the same shop) are both real: each line already on the account
answers for one incoming line, never for two.
"""

import re
from collections import defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.banking import BankAccount, BankTransaction

# An OFX <NAME> is cut at 32 characters, so the OFX line can be the start
# of the CSV's description. A prefix that long is the same line; a short
# one ("CHECK 1" against "CHECK 12") is not.
_PREFIX_MIN = 20

_NON_WORD = re.compile(r"[^0-9A-Z]+")


def normalise_text(text: str | None) -> str:
    """Capitals, letters and digits only, single spaces: "Hvsb loan pmt
    ...3318" and "HVSB LOAN PMT  ...3318" are the same description."""
    return _NON_WORD.sub(" ", (text or "").upper()).strip()


def _texts(*values) -> set[str]:
    return {t for t in (normalise_text(v) for v in values) if t}


def _same_text(a: set[str], b: set[str]) -> bool:
    if not a or not b:
        return not a and not b
    for x in a:
        for y in b:
            if x == y:
                return True
            short, long_ = (x, y) if len(x) <= len(y) else (y, x)
            if len(short) >= _PREFIX_MIN and long_.startswith(short):
                return True
    return False


def _amount_key(amount) -> Decimal:
    return Decimal(str(amount)).quantize(Decimal("0.01"))


def _bank_id_kind(source: str | None) -> str | None:
    """The kind of source whose ids are the bank's own name for a line: an
    OFX, QFX or Web Connect file's FITID (every upload is stored as "ofx"),
    or a feed's transaction id, each feed its own kind. None for a CSV,
    whose id is made here from the row's own date, amount and text, and
    for a line that does not say where it came from."""
    source = (source or "").strip().lower()
    if not source or source.startswith("csv"):
        return None
    return source


def _check_key(number) -> str:
    return str(number or "").strip().lstrip("0")


def cannot_be_the_same_line(source_a, id_a, check_a, source_b, id_b, check_b) -> bool:
    """Two statement lines that say themselves they are different lines,
    whatever else they share (#1794, #1795): the bank gave each an id of
    the same kind and the ids differ, or each carries a check number and
    the numbers differ. Lines from different kinds of source (a CSV and an
    OFX file of one month) say nothing either way, and neither does a line
    with no id or no check number: those are compared by date, amount and
    description as before (#705)."""
    kind = _bank_id_kind(source_a)
    if kind and kind == _bank_id_kind(source_b) and id_a and id_b and id_a != id_b:
        return True
    a, b = _check_key(check_a), _check_key(check_b)
    return bool(a and b and a != b)


def drop_already_imported(
    db: Session,
    bank_account_id: int,
    transactions: list[dict],
    import_source: str | None = None,
) -> tuple[list[dict], int]:
    """The incoming lines not already on the account, and how many were.

    Each dict carries date, amount, payee, and memo or description, and
    optionally its id under "fitid" or "import_id" and its check number.
    A line is already there when a line on the account has its id, or
    failing that its date, amount and normalised description (the payee or
    the description of either side).

    `import_source` is where the incoming lines come from ("ofx", a
    feed's name, "csv_…"). A line on the account from the same kind of
    source with another id of the bank's is another line, however alike
    the two read: a second $100 at the same shop on the same day, in a
    later file than the first, was skipped as a duplicate (#1794)."""
    if not transactions:
        return [], 0
    dates = {t["date"] for t in transactions}
    existing = (
        db.query(BankTransaction)
        .filter(
            BankTransaction.bank_account_id == bank_account_id,
            BankTransaction.date >= min(dates),
            BankTransaction.date <= max(dates),
        )
        .order_by(BankTransaction.id)
        .all()
    )
    pool: dict[tuple, list[BankTransaction]] = defaultdict(list)
    for bt in existing:
        if bt.date in dates:
            pool[(bt.date, _amount_key(bt.amount))].append(bt)

    def _id(txn):
        return txn.get("fitid") or txn.get("import_id") or ""

    # an id the account already holds answers first, so a line matched by
    # its id is never also taken by another line's description
    ids = {_id(t) for t in transactions if _id(t)}
    by_id = {}
    if ids:
        for bt in (
            db.query(BankTransaction)
            .filter(
                BankTransaction.bank_account_id == bank_account_id,
                BankTransaction.import_id.in_(ids),
            )
            .all()
        ):
            by_id.setdefault(bt.import_id, bt)

    duplicate = [False] * len(transactions)
    used: set[int] = set()
    seen: set[str] = set()
    for i, txn in enumerate(transactions):
        key = _id(txn)
        if not key:
            continue
        bt = by_id.get(key)
        if bt is not None:
            duplicate[i] = True
            used.add(bt.id)
        elif key in seen:
            duplicate[i] = True  # the same id twice in one file
        seen.add(key)

    for i, txn in enumerate(transactions):
        if duplicate[i]:
            continue
        mine = _texts(txn.get("payee"), txn.get("memo"), txn.get("description"))
        for bt in pool.get((txn["date"], _amount_key(txn["amount"])), []):
            if bt.id in used:
                continue
            if cannot_be_the_same_line(
                import_source,
                _id(txn),
                txn.get("check_number"),
                bt.import_source,
                bt.import_id,
                bt.check_number,
            ):
                continue
            if _same_text(mine, _texts(bt.payee, bt.description)):
                duplicate[i] = True
                used.add(bt.id)
                break

    fresh = [t for t, dup in zip(transactions, duplicate) if not dup]
    return fresh, len(transactions) - len(fresh)


# The status of a statement line set aside as already in the books: an
# exclusion the import made, not the user (W-116). String(20) holds it; no
# migration. Everything that reads "excluded" reads it as one (EXCLUDED).
IN_BOOKS = "in_books"
EXCLUDED = ("excluded", IN_BOOKS)


def set_aside_already_in_books(db: Session, bank_account: BankAccount, rows) -> int:
    """Statement lines whose posting another statement line already holds.

    A line still unmatched, with no free posting of its amount within the
    auto-match window, while a line outside `rows` on the same account
    with the same date and amount is matched: the books have it already,
    through that line. It is set aside (excluded, so it can be restored)
    rather than left in To review as "not in the books". Its status says
    why, "in_books" beside the "excluded" of a line the user set aside, so
    the review list's Show excluded can say which (W-116). Returns how
    many.

    The other line has to be one this line could be. A line the bank gave
    another id of the same kind, or another check number, is a different
    payment of the same amount on the same day, and a line with nothing in
    the books stays in To review (#1795): it used to be set aside as in
    the books on the date and amount alone."""
    from app.services.bank_matching import AUTO_WINDOW_DAYS, candidate_lines

    if not bank_account.account_id:
        return 0
    rows = [r for r in rows if r.match_status == "unmatched"]
    if not rows:
        return 0
    mine = {r.id for r in rows}
    used: set[int] = set()
    n = 0
    for bt in sorted(rows, key=lambda r: (r.date, r.id)):
        holders = (
            db.query(BankTransaction)
            .filter(
                BankTransaction.bank_account_id == bank_account.id,
                BankTransaction.date == bt.date,
                BankTransaction.amount == bt.amount,
                BankTransaction.transaction_line_id.isnot(None),
                ~BankTransaction.id.in_(mine),
            )
            .order_by(BankTransaction.id)
            .all()
        )
        holder = next(
            (
                h
                for h in holders
                if h.id not in used
                and not cannot_be_the_same_line(
                    bt.import_source,
                    bt.import_id,
                    bt.check_number,
                    h.import_source,
                    h.import_id,
                    h.check_number,
                )
            ),
            None,
        )
        if holder is None:
            continue
        if candidate_lines(
            db, bank_account.account_id, bt.amount, bt.date, AUTO_WINDOW_DAYS
        ):
            continue
        used.add(holder.id)
        bt.match_status = IN_BOOKS
        n += 1
    return n
