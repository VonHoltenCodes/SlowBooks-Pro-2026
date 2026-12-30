"""What a template a person can edit is given, and what it may touch.

An email template (Settings > Email Templates) and a reminder's wording are
text a signed-in person writes, rendered by Jinja. Two rules keep that text
to the values it is shown:

1. It is handed plain values and nothing else: text, numbers, dates, a
   status, and dicts and lists of those. A document goes in as `values_of`
   it, a copy of its fields, never as the record itself: a record is tied to
   the database it was read from, and its public attributes lead back there.
2. `PlainValuesSandbox` reads an attribute or an item, and calls a method,
   only on such a value (and on Jinja's own loop and macro objects, and the
   company's words). Anything else put in a context by mistake renders as
   nothing, as a name the template does not have does.

`not_plain` is the first rule as a check, for the tests of every context a
template is rendered with."""

from __future__ import annotations

import types
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum

from jinja2.runtime import Undefined
from jinja2.sandbox import SandboxedEnvironment
from sqlalchemy import inspect as sa_inspect

_SCALARS = (
    str,
    bytes,
    bool,
    int,
    float,
    Decimal,
    date,
    datetime,
    time,
    timedelta,
    Enum,
    type(None),
)
_HOLDERS = (dict, list, tuple)


def _ours(value) -> bool:
    """The company's words (`terms`): a mode's name and methods that return
    text. It holds no setting and no record."""
    from app.services.terminology import Terms

    return isinstance(value, Terms)


def _jinjas(value) -> bool:
    """Jinja's own objects in a template: the loop, a macro, a namespace."""
    return (type(value).__module__ or "").startswith("jinja2.")


def _readable(value) -> bool:
    return (
        isinstance(value, _SCALARS + _HOLDERS + (Undefined,))
        or _ours(value)
        or _jinjas(value)
    )


def _plain(value):
    """A column's value as a template may hold it; what is neither a plain
    value nor a dict or list of them is left out."""
    if isinstance(value, _SCALARS):
        return value
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return None


class Values(dict):
    """A record's fields for a template. Printed whole (`{{ invoice }}`) it
    is nothing, as a record was only ever its address: a template prints a
    field, and a copy printed whole would put every field of the record,
    the ones no customer is sent among them, into an email."""

    def __str__(self) -> str:
        return ""

    def __repr__(self) -> str:
        return ""

    def __html__(self) -> str:
        return ""


def values_of(record, **inside) -> dict | None:
    """A record's own fields as a dict, read by name as the record's were
    (`invoice.total`, `invoice.customer.name`). `inside` adds what hangs
    off it, already made plain. None for no record."""
    if record is None:
        return None
    out = Values(
        (attr.key, _plain(getattr(record, attr.key)))
        for attr in sa_inspect(type(record)).column_attrs
    )
    out.update(inside)
    return out


def customer_values(customer) -> dict | None:
    if customer is None:
        return None
    return values_of(customer, full_name=_plain(customer.full_name))


def _line_values(line) -> dict:
    return values_of(line, item=values_of(line.item))


def invoice_values(invoice) -> dict:
    """An invoice for its email: its fields, its customer's and contact's,
    and its lines in order, each with its item's."""
    return values_of(
        invoice,
        customer=customer_values(invoice.customer),
        contact=values_of(invoice.contact),
        lines=[_line_values(line) for line in invoice.lines],
    )


def estimate_values(estimate) -> dict:
    """An estimate for its email, as an invoice's, with its job's fields."""
    return values_of(
        estimate,
        customer=customer_values(estimate.customer),
        contact=values_of(estimate.contact),
        job=values_of(estimate.job),
        lines=[_line_values(line) for line in estimate.lines],
    )


def not_plain(value, where: str = "") -> list[str]:
    """Where in a context something other than a plain value sits (rule 1);
    [] when all of it is plain. The company's words are let through."""
    if _ours(value) or isinstance(value, _SCALARS):
        return []
    if isinstance(value, dict):
        return [
            found
            for k, v in value.items()
            for found in not_plain(v, f"{where}.{k}" if where else str(k))
        ]
    if isinstance(value, (list, tuple)):
        return [
            found
            for n, v in enumerate(value)
            for found in not_plain(v, f"{where}[{n}]")
        ]
    return [f"{where}: {type(value).__name__}"]


class PlainValuesSandbox(SandboxedEnvironment):
    """Jinja's sandbox, which refuses private attributes, and rule 2 on top:
    nothing is read from, and nothing is called on, a value that is not a
    plain one."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.filters["attr"] = self._attr

    def _attr(self, obj, name):
        """Jinja's `attr` filter reads an attribute and never an item. A
        document is a copy of its fields here, so `invoice|attr('total')`
        reads the field, as it read the record's."""
        name = str(name)
        if isinstance(obj, dict) and not name.startswith("_"):
            if name in obj:
                return obj[name]
            return self.undefined(obj=obj, name=name)
        return self.getattr(obj, name)

    def getattr(self, obj, attribute):
        if not _readable(obj):
            return self.unsafe_undefined(obj, attribute)
        return super().getattr(obj, attribute)

    def getitem(self, obj, argument):
        if not _readable(obj):
            return self.unsafe_undefined(obj, str(argument))
        return super().getitem(obj, argument)

    def is_safe_attribute(self, obj, attr, value) -> bool:
        return _readable(obj) and super().is_safe_attribute(obj, attr, value)

    def is_safe_callable(self, obj) -> bool:
        if not super().is_safe_callable(obj):
            return False
        if _ours(obj) or _jinjas(obj):
            return True
        # range, dict and the rest of what Jinja gives every template
        if any(obj is given for given in self.globals.values()):
            return True
        # a method of a plain value (`company.get`, `name.upper`), also when
        # the sandbox has wrapped it (str.format)
        owner = getattr(getattr(obj, "__wrapped__", obj), "__self__", None)
        return (
            owner is not None
            and not isinstance(owner, (type, types.ModuleType))
            and _readable(owner)
        )
