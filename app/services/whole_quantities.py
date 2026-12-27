# ============================================================================
# Items that take whole quantities only (#1885).
#
# Every quantity is a decimal, and a company that sells by the each never
# wants 2.5 of one. Two things say an item takes whole quantities:
#
#   - the company's "Allow fractional quantities" setting turned off
#     (allow_fractional_quantities), which covers every item, services and
#     hours billed included; and
#   - the item's own "Allow fractional quantities" box unticked
#     (items.allows_fractional_quantity).
#
# takes_whole_only() is that rule, and the only place it is written. The
# rest of this file is what asks it: the check a document runs over its
# lines where it validates them (refuse_fractional_lines, or
# fractional_line_sentence for a caller with its own way of refusing), the
# check a count change runs (refuse_fractional_change), and the backstop on
# the one function every stock movement is written by (refuse_fractional_
# movement, called from inventory_service._append_movement).
#
# A quantity is checked when a person enters or changes it. One saved
# earlier is left as it is: an edit that sends a line back unchanged keeps
# it (``before``), a document made from a saved one (an estimate turned
# into an invoice, a recurring invoice's run, a purchase order received)
# carries that document's quantities, and a void or reversal takes out
# exactly what went in. Nothing is rounded for anyone.
# ============================================================================

from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import Session

from app.models.items import Item, MovementType
from app.services.settings_service import get_setting_raw
from app.services.terminology import Sentence, said

ALLOW_SETTING = "allow_fractional_quantities"
NEW_ITEMS_SETTING = "new_items_allow_fractional_quantities"

# Set on a session (db.info) once the quantities a request moves have been
# through a check here, or are a saved document's own: see quantities_stand.
_STAND = "whole_quantities_stand"
# The lines of a saved document a new one is being made from: see standing.
_SAVED = "whole_quantities_saved_lines"


def fractions_allowed(db: Session) -> bool:
    """The company's "Allow fractional quantities" setting. On unless set
    to "false"."""
    return get_setting_raw(db, ALLOW_SETTING) != "false"


def new_items_allow_fractions(db: Session) -> bool:
    """What a new item's "Allow fractional quantities" box starts as (the
    company's "New items allow fractional quantities" setting). On unless
    set to "false"."""
    return get_setting_raw(db, NEW_ITEMS_SETTING) != "false"


def takes_whole_only(db: Session, item: Optional[Item], company=None) -> bool:
    """THE RULE: an item takes whole quantities only when the company does
    not allow fractional quantities, or the item's own box is off. A line
    with no item is not an item's quantity and is never held to it.
    ``company`` is fractions_allowed(db) when the caller already has it."""
    if item is None:
        return False
    if company is None:
        company = fractions_allowed(db)
    return not company or item.allows_fractional_quantity is False


def whole_only_item_ids(db: Session) -> set[int]:
    """Every item that takes whole quantities only."""
    query = db.query(Item.id)
    if fractions_allowed(db):
        query = query.filter(Item.allows_fractional_quantity.is_(False))
    return {item_id for (item_id,) in query}


def _decimal(value) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def is_whole(quantity) -> bool:
    """Whether a quantity is a whole number: 2, 2.0000, -3 and 0 are; 2.5
    is not. A blank or a figure that is no number is left to the check that
    refuses it as such."""
    d = _decimal(quantity)
    return d is None or d == d.to_integral_value()


def plain(quantity) -> str:
    """A quantity in plain figures for a sentence: 2, -4, 2.5; never a tail
    of zeros."""
    d = _decimal(quantity) or Decimal("0")
    text = format(d.normalize(), "f")
    return "0" if text in ("0", "-0") else text


def sentence(item_name: str, quantity) -> Sentence:
    """'Widget takes whole quantities, and 2.5 is not one.' The item's name
    is the company's own word: built with said(), so a company that calls
    its customers something else does not have the name reworded."""
    return said(
        "{} takes whole quantities, and {} is not one.", item_name, plain(quantity)
    )


def line_sentence(line_no: int, item_name: str, quantity) -> Sentence:
    """'Line 2: Widget takes whole quantities, and 2.5 is not one.'"""
    return f"Line {line_no}: " + sentence(item_name, quantity)


def _field(line: Any, name: str):
    if isinstance(line, dict):
        return line.get(name)
    return getattr(line, name, None)


def fractional_lines(
    db: Session,
    lines: Iterable,
    before: Iterable = (),
    *,
    quantity: str = "quantity",
    item: str = "item_id",
) -> list[tuple[int, Item, Decimal]]:
    """The lines that carry a quantity that is not whole on an item that
    takes whole quantities only, as (index, item, quantity), in order.

    ``lines`` are a request's lines or stored rows (objects or dicts) that
    name their item and quantity by ``item`` and ``quantity``. ``before``
    is the document's stored lines when this is an edit: a line sent back
    with the item and quantity a stored line has is that older line, left
    alone, once for each stored line it matches."""
    wanted = []
    for index, line in enumerate(lines or ()):
        item_id = _field(line, item)
        qty = _decimal(_field(line, quantity))
        if not item_id or qty is None or is_whole(qty):
            continue
        wanted.append((index, item_id, qty))
    if not wanted:
        return []
    kept: dict[tuple[int, Decimal], int] = {}
    for line in before or ():
        item_id = _field(line, item)
        qty = _decimal(_field(line, quantity))
        if item_id and qty is not None:
            kept[(item_id, qty)] = kept.get((item_id, qty), 0) + 1
    # the lines of a saved document this one is being made from (standing)
    for line in db.info.get(_SAVED) or ():
        item_id = _field(line, "item_id")
        qty = _decimal(_field(line, "quantity"))
        if item_id and qty is not None:
            kept[(item_id, qty)] = kept.get((item_id, qty), 0) + 1
    company = fractions_allowed(db)
    items = {
        row.id: row
        for row in db.query(Item).filter(Item.id.in_({w[1] for w in wanted})).all()
    }
    out = []
    for index, item_id, qty in wanted:
        if kept.get((item_id, qty)):
            kept[(item_id, qty)] -= 1
            continue
        row = items.get(item_id)
        if takes_whole_only(db, row, company):
            out.append((index, row, qty))
    return out


@contextmanager
def standing(db: Session, saved_lines: Iterable):
    """While a document is made from a saved one through that document's
    own create (a memorized bill entered, a credit memo voided and
    replaced, a billing schedule's invoice), the saved lines stand: a line
    that carries the item and quantity one of them has is not asked to be
    whole, exactly as an edit's ``before`` lines are not."""
    had = db.info.get(_SAVED)
    db.info[_SAVED] = list(had or ()) + list(saved_lines or ())
    try:
        yield
    finally:
        if had is None:
            db.info.pop(_SAVED, None)
        else:
            db.info[_SAVED] = had


def quantities_stand(db: Session) -> None:
    """Tell the backstop the quantities this request moves are settled:
    they went through a check here line by line (which lets a saved line
    stand), or they are a saved document's own (a recurring invoice's run,
    an estimate turned into an invoice, a purchase order received). Without
    it, a movement of a fraction of a whole-only item is refused."""
    db.info[_STAND] = True


def refuse_fractional_lines(
    db: Session,
    lines: Iterable,
    before: Iterable = (),
    *,
    field: str = "lines",
    quantity: str = "quantity",
    item: str = "item_id",
) -> None:
    """A document's check of its lines: each line with a quantity that is
    not whole on a whole-only item is refused (422), named by its place in
    ``field`` so the answer reads 'Line 2: Widget takes whole quantities,
    and 2.5 is not one.'"""
    found = fractional_lines(db, lines, before, quantity=quantity, item=item)
    if found:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", field, index),
                    "msg": "Value error, " + sentence(row.name, qty),
                    "input": None,
                }
                for index, row, qty in found
            ]
        )
    quantities_stand(db)


def fractional_line_sentence(
    db: Session,
    lines: Iterable,
    before: Iterable = (),
    *,
    quantity: str = "quantity",
    item: str = "item_id",
) -> Optional[str]:
    """The same check for a caller that refuses in its own way (a service
    that raises ValueError, an import that reports a row): the sentence for
    every such line, or None when there is none."""
    found = fractional_lines(db, lines, before, quantity=quantity, item=item)
    if not found:
        quantities_stand(db)
        return None
    return Sentence(" ").join(
        line_sentence(index + 1, row.name, qty) for index, row, qty in found
    )


def change_sentence(db: Session, item: Item, delta, on_hand=None) -> Optional[str]:
    """A change to an item's count (an adjustment, an opening quantity):
    refused for a whole-only item unless the change is a whole number, or
    it brings a count that is not whole to one that is (how an item whose
    count has a fraction from before is put right). ``on_hand`` is the
    count before the change; left out, the item's own (0 for a count that
    is being set, so the count set is what must be whole)."""
    if is_whole(delta) or not takes_whole_only(db, item):
        return None
    if on_hand is None:
        on_hand = item.quantity_on_hand
    after = (_decimal(on_hand) or Decimal("0")) + (_decimal(delta) or Decimal("0"))
    if is_whole(after):
        return None
    return sentence(item.name, delta)


def refuse_fractional_movement(
    db: Session,
    item: Item,
    quantity,
    movement_type: MovementType,
    reverses_movement_id: Optional[int] = None,
) -> None:
    """The backstop, on the one function every stock movement is written
    by: a movement of a fraction of a whole-only item that no check let
    through is refused. Let through: a movement the system makes to void or
    reverse an older one (it takes out exactly what went in), one that
    brings the count back to a whole number, and the movements of a request
    whose quantities were checked or stand (quantities_stand)."""
    if is_whole(quantity):
        return
    if movement_type == MovementType.VOID or reverses_movement_id:
        return
    if db.info.get(_STAND):
        return
    problem = change_sentence(db, item, quantity)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
