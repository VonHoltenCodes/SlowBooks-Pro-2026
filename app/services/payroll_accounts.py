"""Where a pay run posts (#620).

One table of the payroll posting pieces: the settings key that names an
account for each, the kinds of account it takes, and the seeded account it
posts to when none is chosen (the numbers process_pay_run always used, so a
company that chooses nothing posts exactly as before). The settings save
checks a choice against this table, the Settings page draws its pickers from
it (GET /api/settings/payroll-accounts) and process_pay_run resolves every
piece through it.

Net pay is the piece the issue was about: it always credited 1000 Checking,
so a company that pays the wages later had no way to hold them in 2300
Payroll Liabilities. It now takes a bank account or a liability. The other
pieces take an expense (or cost of goods sold) account or a liability, as
the seeded one is.

Each state item (disability, paid leave, workers' compensation, transit) is
a piece too (#1731), kept apart from the others in STATE_PIECES: with no
account chosen it is part of Other payroll deductions payable, wherever that
posts, and a run looks one up only when it owes the item.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.payroll import Employee, PayStub
from app.models.settings import Settings
from app.services.account_label import label_for
from app.services.control_accounts import also_name_ok, is_control_account
from app.services.settings_service import get_setting_raw
from app.services.state_items import STATE_ITEMS

# Where the pickers are, for a sentence that sends someone to fix a choice.
SETTINGS_PLACE = "Settings → Payroll Accounts"


@dataclass(frozen=True)
class PostingPiece:
    key: str  # the settings key holding the chosen account id ("" = default)
    label: str  # the piece, as the page and a refusal name it
    kinds: tuple[str, ...]  # the account kinds it takes: bank | liability | expense
    numbers: tuple[str, ...]  # the seeded defaults, first one found wins
    hint: str = ""  # one sentence under the picker


PIECES: tuple[PostingPiece, ...] = (
    PostingPiece(
        "payroll_net_pay_account_id",
        "Net pay",
        ("bank", "liability"),
        ("1000",),
        "The bank account the net pay leaves when the run is processed, or a "
        "liability account (2300 Payroll Liabilities) when the wages are paid "
        "later.",
    ),
    PostingPiece(
        "payroll_wages_account_id",
        "Gross wages",
        ("expense",),
        ("6110", "6000"),
    ),
    PostingPiece(
        "payroll_employer_tax_account_id",
        "Employer payroll taxes",
        ("expense",),
        ("6120", "6000"),
    ),
    PostingPiece(
        "payroll_federal_withholding_account_id",
        "Federal income tax withheld",
        ("liability",),
        ("2310", "2300"),
    ),
    PostingPiece(
        "payroll_state_withholding_account_id",
        "State income tax withheld",
        ("liability",),
        ("2320", "2300"),
    ),
    PostingPiece(
        "payroll_social_security_account_id",
        "Social Security payable",
        ("liability",),
        ("2330", "2300"),
        "The share withheld and the employer's share, together.",
    ),
    PostingPiece(
        "payroll_medicare_account_id",
        "Medicare payable",
        ("liability",),
        ("2340", "2300"),
        "Both shares, as for Social Security.",
    ),
    PostingPiece(
        "payroll_futa_account_id",
        "FUTA payable",
        ("liability",),
        ("2350", "2300"),
    ),
    PostingPiece(
        "payroll_suta_account_id",
        "SUTA payable",
        ("liability",),
        ("2360", "2300"),
        "The employer's state unemployment, and the employee's share in the "
        "states that withhold one (Alaska, New Jersey, Pennsylvania).",
    ),
    PostingPiece(
        "payroll_other_deductions_account_id",
        "Other payroll deductions payable",
        ("liability",),
        ("2370", "2300"),
        "Garnishments, state taxes other than income tax and unemployment, and "
        "deductions typed on a stub with no benefit code. A state item given "
        "an account of its own below posts there instead.",
    ),
)
OTHER_DEDUCTIONS_KEY = "payroll_other_deductions_account_id"
# One per state item (#1731); its default is wherever Other payroll
# deductions payable posts, so `numbers` is not its own to say.
STATE_PIECES: tuple[PostingPiece, ...] = tuple(
    PostingPiece(item.key, item.label, ("liability",), ()) for item in STATE_ITEMS
)
PIECE_BY_KEY = {piece.key: piece for piece in PIECES + STATE_PIECES}
KINDS = ("bank", "liability", "expense")

_WANTED = {
    ("bank", "liability"): "a bank account or a liability account",
    ("expense",): "an expense or cost of goods sold account",
    ("liability",): "a liability account",
}


def wanted(piece: PostingPiece) -> str:
    """What the piece takes, for a refusal: "a liability account"."""
    return _WANTED[piece.kinds]


def kind_of(acct: Account) -> str | None:
    """The posting kind an account is: "bank" (an asset flagged as a bank),
    "liability" (a liability that is not a credit card), "expense" (an
    expense or cost of goods sold account); None for anything else."""
    if acct.account_type == AccountType.ASSET:
        return "bank" if acct.bank_kind == "bank" else None
    if acct.account_type == AccountType.LIABILITY:
        return None if acct.bank_kind else "liability"
    if acct.account_type in (AccountType.EXPENSE, AccountType.COGS):
        return "expense"
    return None


def account_problem(acct: Account | None, piece: PostingPiece, db=None) -> str:
    """The sentence that refuses `acct` for `piece`, or "" when it will do:
    it must exist, be active, be a kind the piece takes, and, for a payable,
    not be a credit card or a control liability (2000 Accounts Payable, 2200
    Sales Tax Payable), whose balance is kept by its own documents."""
    if acct is None:
        return f"The chosen {piece.label} account does not exist."
    if acct.is_active is False:
        return f"The chosen {piece.label} account is inactive."
    if "liability" in piece.kinds and acct.bank_kind == "credit_card":
        return f"The {piece.label} account cannot be a credit card."
    kind = kind_of(acct)
    if kind not in piece.kinds:
        return f"The {piece.label} account must be {wanted(piece)}."
    if kind == "liability" and is_control_account(
        acct, db is not None and also_name_ok(db)
    ):
        return (
            f"The {piece.label} account cannot be {label_for(acct, db)}: that "
            "account's balance is kept by its own documents. Choose another "
            "liability account."
        )
    return ""


def parse_id(value) -> int | None:
    """The account id a setting or a form holds, or None when it is not one."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def default_account(db: Session, piece: PostingPiece) -> Account | None:
    """The seeded account the piece posts to when none is chosen: the first
    of its numbers that is in the chart (6110 Wages & Salaries, else 6000 on
    an un-migrated chart; a payable, else the umbrella 2300)."""
    for number in piece.numbers:
        acct = db.query(Account).filter(Account.account_number == number).first()
        if acct is not None:
            return acct
    return None


def eligible_accounts(db: Session, kind: str) -> list[Account]:
    """Every active account a piece of this kind may be pointed at, in chart
    order: the rule account_problem enforces, for the pickers."""
    rows = (
        db.query(Account)
        .filter(Account.is_active.isnot(False))
        .order_by(Account.account_number, Account.name)
        .all()
    )
    nonprofit = also_name_ok(db)
    return [
        acct
        for acct in rows
        if kind_of(acct) == kind
        and not (kind == "liability" and is_control_account(acct, nonprofit))
    ]


class PayrollAccountProblem(ValueError):
    """A chosen posting account that no longer works; str() says which and
    where to fix it."""


def _chosen_account(db: Session, piece: PostingPiece) -> Account | None:
    """The account chosen for the piece, None when none is; raises
    PayrollAccountProblem when the one chosen no longer works."""
    raw = get_setting_raw(db, piece.key)
    if not raw:
        return None
    acct_id = parse_id(raw)
    acct = db.get(Account, acct_id) if acct_id is not None else None
    problem = account_problem(acct, piece, db)
    if problem:
        raise PayrollAccountProblem(
            f"{problem} Choose another under {SETTINGS_PLACE}, then "
            "process the pay run again."
        )
    return acct


def posting_accounts(db: Session) -> dict[str, int | None]:
    """The account id each piece posts to: the chosen account when one is
    set, else the first seeded default in the chart (None when neither is
    there, which process_pay_run reports as it always has). A chosen account
    that no longer works (deleted, made inactive, retyped since it was chosen)
    raises PayrollAccountProblem rather than posting the piece somewhere
    else."""
    out: dict[str, int | None] = {}
    for piece in PIECES:
        chosen = _chosen_account(db, piece)
        if chosen is None:
            chosen = default_account(db, piece)
        out[piece.key] = chosen.id if chosen is not None else None
    return out


def state_item_accounts(db: Session, keys) -> dict[str, int]:
    """The account chosen for each of these state items (#1731), by its
    settings key. One with none chosen is left out: it posts with the other
    deductions. A chosen account that no longer works raises
    PayrollAccountProblem, as for every piece; only the items asked for are
    looked at, so another state's never stops a run."""
    out: dict[str, int] = {}
    for piece in STATE_PIECES:
        if piece.key in keys:
            chosen = _chosen_account(db, piece)
            if chosen is not None:
                out[piece.key] = chosen.id
    return out


def chosen_state_items(db: Session) -> dict[str, int]:
    """Every state item with an account saved for it, working or not: the
    settings keys and the account ids they hold."""
    rows = db.query(Settings.key, Settings.value).filter(
        Settings.key.in_([piece.key for piece in STATE_PIECES])
    )
    found = {key: parse_id(value) for key, value in rows if value}
    return {key: acct_id for key, acct_id in found.items() if acct_id is not None}


def _states_paid(db: Session) -> set[str]:
    """The states this company runs payroll in: where its employees work and
    where any stub was worked."""
    return {
        (state or "").strip().upper()
        for column in (Employee.work_state, PayStub.work_state)
        for (state,) in db.query(column).distinct()
    } - {""}


def describe(db: Session) -> dict:
    """What the Settings page draws (#620): the pieces in posting order, each
    with its key, label, hint, the kinds it takes and what that is in words,
    the account chosen for it ("" for the default), the seeded default it
    posts to when none is chosen, and, when the chosen account no longer
    works, the sentence that says so; and, per kind, the active accounts a
    piece of that kind may be pointed at, labelled as the company labels
    accounts. `state_pieces` are the state items (#1731) in the same shape,
    each with its `state` and `in_use`: an account is chosen for it, or the
    company pays people in that state. Its default is the account Other
    payroll deductions payable posts to."""
    from app.services.settings_service import use_account_numbers
    from app.services.account_label import account_label

    numbered = use_account_numbers(db)

    def words(acct):
        return {
            "id": acct.id,
            "label": account_label(acct.account_number, acct.name, numbered, " "),
        }

    def described(piece, default):
        raw = get_setting_raw(db, piece.key) or ""
        acct = problem = None
        if raw:
            acct_id = parse_id(raw)
            acct = db.get(Account, acct_id) if acct_id is not None else None
            problem = account_problem(acct, piece, db)
        return acct, {
            "key": piece.key,
            "label": piece.label,
            "hint": piece.hint,
            "kinds": list(piece.kinds),
            "wanted": wanted(piece),
            "chosen": raw,
            "problem": problem or "",
            "default": words(default) if default is not None else None,
        }

    pieces = []
    other = None  # where the state items with no account of their own post
    for piece in PIECES:
        default = default_account(db, piece)
        acct, row = described(piece, default)
        pieces.append(row)
        if piece.key == OTHER_DEDUCTIONS_KEY:
            other = acct or default
    states = _states_paid(db)
    state_pieces = []
    for item, piece in zip(STATE_ITEMS, STATE_PIECES):
        _acct, row = described(piece, other)
        row["state"] = item.state
        row["in_use"] = bool(row["chosen"]) or item.state in states
        state_pieces.append(row)
    choices = {
        kind: [words(acct) for acct in eligible_accounts(db, kind)] for kind in KINDS
    }
    return {"pieces": pieces, "state_pieces": state_pieces, "choices": choices}
