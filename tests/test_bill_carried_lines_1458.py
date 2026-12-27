"""Why a bill carried in by an import offers no line changes (#1458).

A bill the QuickBooks Online import carried over as an open balance (#713)
has no posting of its own, and the server keeps its lines and amount as they
came: any change to them is refused, and so is a blank line added or the
lines put in another order (the lines sent must be the lines stored, in
their order). So the bill's Edit form shows its lines locked, with no line
to add, insert, move or remove, and says why; `carried_over` on the bill
tells it (tests/test_line_move_keys_1458.py). Every other bill, whatever
made it, edits as any bill does: an inserted line takes none of what an
existing line carries (tests/test_line_insert_1411.py).
"""

from app.models.bills import Bill
from tests.test_qbo_ap_aging_713 import _files


def _carried(client, db_session):
    r = client.post("/api/migration/qbo_export/import", files=_files())
    assert r.status_code == 200, r.text
    return db_session.query(Bill).filter(Bill.bill_number == "B-100").one()


def test_a_blank_line_inserted_on_a_carried_bill_is_refused(
    client, db_session, seed_accounts
):
    """Why the form offers no insert there: the blank line the form would
    send is a change to the carried lines, and the save is refused."""
    bill = _carried(client, db_session)
    line = bill.lines[0]
    same = {
        "id": line.id,
        "account_id": line.account_id,
        "description": line.description,
        "quantity": 1,
        "rate": float(line.rate),
    }
    blank = {"account_id": None, "description": "", "amount": 0}
    for lines in ([blank, same], [same, blank]):
        r = client.put(f"/api/bills/{bill.id}", json={"lines": lines})
        assert r.status_code == 409, r.text
        assert "carried over from QuickBooks Online" in r.json()["detail"]
    # the line as it came still saves
    r = client.put(f"/api/bills/{bill.id}", json={"lines": [same]})
    assert r.status_code == 200, r.text
