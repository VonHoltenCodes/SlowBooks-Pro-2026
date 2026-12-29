"""The state payroll items a pay run posts, by state and kind (#1731).

Besides state income tax and state unemployment, a state can have items of
its own withheld from the employee, charged to the employer, or both:
disability, paid leave, workers' compensation, transit. Each is paid to its
own agency, so each can be given a liability account of its own under
Settings → Payroll Accounts; one with none posts to Other payroll deductions
payable, with the garnishments, as every one did before.

A stub keeps its items in its detail, each named by the label the state's
tables give it. This is the list that gathers those labels into items: the
employee's part and the employer's part of one program are one item, owed
together. An item added to a state's tables is added here too (a test holds
the two together); the employee's share of state unemployment is not here,
as it is owed from the SUTA payable account (#1730).
"""

import json
from dataclasses import dataclass
from decimal import Decimal

from app.services.accounting import _q
from app.services.local_tax import stub_total
from app.services.state_tax import employee_unemployment, state_name

ZERO = Decimal("0")


@dataclass(frozen=True)
class StateItem:
    state: str
    kind: str  # with the state, what the settings key is made of
    short: str  # "WA PFML"
    program: str  # the program in words, after the state's name
    employee: tuple[str, ...] = ()  # the detail labels withheld from pay
    employer: tuple[str, ...] = ()  # and those charged to the employer

    @property
    def key(self) -> str:
        return f"payroll_state_{self.state.lower()}_{self.kind}_account_id"

    @property
    def label(self) -> str:
        return f"{state_name(self.state)} {self.program}"

    @property
    def line(self) -> str:
        """The journal line's description. The liability report reads a
        posted run's line by it (tax_liability), so a program's words stay
        as they are once runs have posted with them."""
        return f"{self.label} payable"


def _both(short: str) -> dict:
    return {"employee": (f"{short} (employee)",), "employer": (f"{short} (employer)",)}


STATE_ITEMS: tuple[StateItem, ...] = (
    StateItem("CA", "sdi", "CA SDI", "disability insurance", ("CA SDI",)),
    StateItem(
        "CO",
        "famli",
        "CO FAMLI",
        "family and medical leave insurance",
        **_both("CO FAMLI"),
    ),
    StateItem("CT", "paid_leave", "CT Paid Leave", "paid leave", ("CT Paid Leave",)),
    StateItem(
        "DE", "paid_leave", "DE Paid Leave", "paid leave", **_both("DE Paid Leave")
    ),
    StateItem(
        "DC",
        "pfl",
        "DC PFL",
        "paid family leave",
        employer=("DC Paid Family Leave (employer)",),
    ),
    StateItem(
        "HI",
        "tdi",
        "HI TDI",
        "temporary disability insurance",
        ("HI Temporary Disability Insurance",),
    ),
    StateItem(
        "ME",
        "pfml",
        "ME PFML",
        "paid family and medical leave",
        **_both("ME Paid Family and Medical Leave"),
    ),
    StateItem(
        "MD",
        "famli",
        "MD FAMLI",
        "family and medical leave insurance",
        **_both("MD FAMLI"),
    ),
    StateItem(
        "MA", "pfml", "MA PFML", "paid family and medical leave", **_both("MA PFML")
    ),
    StateItem(
        "MN", "paid_leave", "MN Paid Leave", "paid leave", **_both("MN Paid Leave")
    ),
    StateItem(
        "NJ",
        "tdi",
        "NJ TDI",
        "disability insurance",
        ("NJ disability insurance (employee)",),
    ),
    StateItem(
        "NJ", "fli", "NJ FLI", "family leave insurance", ("NJ family leave insurance",)
    ),
    StateItem("NY", "sdi", "NY SDI", "disability insurance", ("NY SDI",)),
    StateItem("NY", "pfl", "NY PFL", "paid family leave", ("NY PFL",)),
    StateItem(
        "OR", "paid_leave", "OR Paid Leave", "paid leave", **_both("OR Paid Leave")
    ),
    StateItem(
        "OR",
        "transit",
        "OR Transit",
        "statewide transit tax",
        ("OR statewide transit tax",),
    ),
    StateItem(
        "RI",
        "tdi",
        "RI TDI",
        "temporary disability insurance",
        ("RI Temporary Disability Insurance",),
    ),
    StateItem(
        "VT",
        "child_care",
        "VT Child Care",
        "child care contribution",
        employer=("VT Child Care Contribution (employer)",),
    ),
    StateItem(
        "WA", "pfml", "WA PFML", "paid family and medical leave", **_both("WA PFML")
    ),
    StateItem("WA", "cares", "WA Cares", "long-term care (WA Cares)", ("WA Cares",)),
    StateItem("WA", "lni", "WA L&I", "workers' compensation (L&I)", **_both("WA L&I")),
)
ITEM_BY_KEY = {item.key: item for item in STATE_ITEMS}
ITEM_BY_LINE = {item.line: item for item in STATE_ITEMS}


def amounts(stub) -> dict[str, Decimal]:
    """What a pay stub owes for each state item, by the item's key: the
    employee's part and the employer's together, zero ones left out.

    Read from the stub's detail and held to what the stub withheld and was
    charged as "other" (less the unemployment share and the jurisdictions'
    local taxes, which are owed elsewhere), so the items never take more out
    of the umbrella account than the stub put there."""
    try:
        detail = json.loads(getattr(stub, "detail_json", None) or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(detail, dict):
        return {}

    room = {
        "employee": _q(stub.state_other_employee or 0)
        - _q(employee_unemployment(stub))
        - _q(stub_total(stub)),
        "employer": _q(stub.state_other_employer or 0),
    }
    out: dict[str, Decimal] = {}
    for item in STATE_ITEMS:
        owed = ZERO
        for side in room:
            for label in getattr(item, side):
                try:
                    named = _q(Decimal(str(detail.get(label) or 0)))
                except (ArithmeticError, ValueError):
                    continue
                taken = max(ZERO, min(named, room[side]))
                room[side] -= taken
                owed += taken
        if owed:
            out[item.key] = owed
    return out
