"""W-2 box 12 code TT, qualified overtime (#1924): an amount entered for an
employee and a year, printed in box 12 and carried in the API's `box12`,
with boxes 1, 3 and 5 and the W-3 as they were; the note for an employee
with overtime hours and no amount; who may enter it; the audit log line;
and Form history's Check. Every name and number here is made up."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.w2_box12 import W2Box12Amount
from app.services import w2_box12
from app.services.document_audit import form_content_hash
from app.services.tax_forms import w2_w3
from tests import made_up
from tests.test_rbac_users import _login_as, _mk_user
from tests.test_w2_box12_1728 import COMPANY, _code, _emp, _enroll, _ok

D = Decimal
NOTE = (
    "{} Ortiz: {} overtime hours on 2026 paychecks and no amount entered for "
    "box 12 code TT of the W-2. Code TT is the year's qualified overtime pay, "
    "which the employee needs to claim the overtime deduction. Only the "
    "premium part of overtime that the Fair Labor Standards Act requires "
    'counts (the "half" of time-and-a-half), so work out the figure and enter '
    "it under W-2 / W-3 on the Tax Forms page; enter 0 if none of it qualifies."
)


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _run(client, emp, overtime=0, month="07", process=True, **stub):
    run = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": f"2026-{month}-01",
                "period_end": f"2026-{month}-14",
                "pay_date": f"2026-{month}-17",
                "stubs": [
                    {
                        "employee_id": emp,
                        "hours": 80,
                        "overtime_hours": overtime,
                        **stub,
                    }
                ],
            },
        )
    )
    if process:
        _ok(client.post(f"/api/payroll/{run['id']}/process"))
    return run


def _put(client, emp, amount, year=2026, **kw):
    return client.put(
        f"/api/tax-forms/w2/{emp}/box12",
        json={"year": year, "amount": amount, **kw},
    )


def _w2(db, emp):
    db.expire_all()
    return w2_w3.compute_w2(db, 2026, emp)


def _page(db, emp):
    db.expire_all()
    return w2_w3.render_w2_html(db, 2026, emp, COMPANY)


def _listed(client, year=2026):
    return _ok(client.get(f"/api/tax-forms/w2-box12?year={year}"))


# ---------------------------------------------------------------------------
# The amount on the W-2
# ---------------------------------------------------------------------------
def test_the_amount_is_in_box_12_and_nothing_else_moves(client, db_session):
    emp = _emp(client)
    _run(client, emp, overtime=6)
    before = _w2(db_session, emp)
    page = _page(db_session, emp)
    w3 = w2_w3.compute_w3(db_session, 2026)
    assert "box12" not in before and "Box 12" not in page

    body = _ok(_put(client, emp, "139.13"))
    assert body["employees"] == [
        {
            "employee_id": emp,
            "name": "Lena Ortiz",
            "overtime_hours": "6.00",
            "amounts": {"TT": "139.13"},
        }
    ]
    assert body["notes"] == []
    after = _w2(db_session, emp)
    assert after.pop("box12") == [{"code": "TT", "amount": D("139.13")}]
    # boxes 1, 3 and 5 and every other figure are as they were; no box 13
    assert after == before
    # the W-3 has no total for it
    db_session.expire_all()
    assert w2_w3.compute_w3(db_session, 2026) == w3
    assert form_content_hash(COMPANY, w2_w3.compute_w3(db_session, 2026)) == (
        form_content_hash(COMPANY, w3)
    )

    # only a box 12 slot is added to the printed W-2
    new = _page(db_session, emp)
    slot = new[new.index("Box 12a &mdash;") :]
    slot = slot[: slot.index("</tr>")]
    assert "Box 12a &mdash; Qualified overtime compensation" in slot
    assert "TT $139.13" in slot
    assert new.count("FORM W-2") == 1 and "Box 12b" not in new
    start = new.rindex("<tr>", 0, new.index("Box 12a &mdash;"))
    end = new.index("</tr>", start) + len("</tr>")
    assert "".join((new[:start] + new[end:]).split()) == "".join(page.split())

    # the API's shapes
    one = _ok(client.get(f"/api/tax-forms/w2/{emp}?year=2026"))
    assert [(x["code"], D(str(x["amount"]))) for x in one["box12"]] == [
        ("TT", D("139.13"))
    ]
    every = _ok(client.get("/api/tax-forms/w2?year=2026"))
    assert every["w2"][0]["box12"] == one["box12"]
    assert "box12a_deferred_compensation" not in every["w3"]
    form = _ok(client.post(f"/api/payroll/forms/w2/{emp}?year=2026"))
    assert form["box_12"] == [{"code": "TT", "amount": "139.13"}]
    assert "box_13_retirement_plan" not in form and "warnings" not in form
    assert "box_12a" not in _ok(client.post("/api/payroll/forms/w3/2026"))


def test_it_is_changed_set_to_zero_and_taken_away(client, db_session):
    emp = _emp(client)
    _run(client, emp, overtime=4.5)
    _ok(_put(client, emp, 100))
    assert _ok(_put(client, emp, "120.50"))["employees"][0]["amounts"] == {
        "TT": "120.50"
    }
    assert db_session.query(W2Box12Amount).count() == 1
    assert _w2(db_session, emp)["box12"] == [{"code": "TT", "amount": D("120.50")}]
    # zero: none of the overtime qualifies. Nothing prints, and no note
    body = _ok(_put(client, emp, 0))
    assert body["employees"][0]["amounts"] == {"TT": "0.00"}
    assert body["notes"] == []
    assert "box12" not in _w2(db_session, emp)
    # null takes the entry away, and the note is back
    body = _ok(_put(client, emp, None))
    assert body["employees"][0]["amounts"] == {}
    assert body["notes"] == [NOTE.format("Lena", "4.5")]
    assert db_session.query(W2Box12Amount).count() == 0
    assert _ok(_put(client, emp, None))["notes"] == body["notes"]


def test_it_sits_after_the_benefit_codes_and_a_fifth_goes_on_another_form(
    client, db_session
):
    emp = _emp(client)
    for n, letter in enumerate(["DD", "D", "W", "AA"]):
        _enroll(client, emp, _code(client, f"C{n}", 10 + n, w2_box12_employee=letter))
    _run(client, emp)
    _ok(_put(client, emp, 75))
    w2 = _w2(db_session, emp)
    assert [x["code"] for x in w2["box12"]] == ["D", "W", "AA", "DD", "TT"]
    assert w2["box13_retirement_plan"] is True
    forms = w2_w3.w2_forms(w2, w2_w3.w2_state_lines(db_session, 2026, emp))
    assert [[x["code"] for x in f["box12"]] for f in forms] == [
        ["D", "W", "AA", "DD"],
        ["TT"],
    ]
    first, second = _page(db_session, emp).split("Form 2 of 2")
    assert "TT $75.00" not in first and "TT $75.00" in second
    assert "Box 12a &mdash; Qualified overtime compensation" in second
    assert "more than four in box 12" in second
    # the W-3's box 12a is the deferrals alone: D and AA
    w3 = w2_w3.compute_w3(db_session, 2026)
    assert w3["box12a_deferred_compensation"] == D("24.00")


def test_each_employee_and_year_has_its_own(client, db_session):
    ann, bea = _emp(client, "Ann"), _emp(client, "Bea")
    _run(client, ann, overtime=2)
    _run(client, bea, overtime=3)
    _ok(_put(client, ann, 40))
    _ok(_put(client, ann, 55, year=2027))
    assert _w2(db_session, ann)["box12"] == [{"code": "TT", "amount": D("40.00")}]
    assert "box12" not in _w2(db_session, bea)
    assert [e["amounts"] for e in _listed(client)["employees"]] == [
        {"TT": "40.00"},
        {},
    ]
    assert _listed(client, 2027)["employees"] == [
        {
            "employee_id": ann,
            "name": "Ann Ortiz",
            "overtime_hours": "0",
            "amounts": {"TT": "55.00"},
        }
    ]


# ---------------------------------------------------------------------------
# What is refused
# ---------------------------------------------------------------------------
def test_refusals_say_why_and_keep_nothing(client, db_session):
    emp = _emp(client)
    r = _put(client, emp, 50, year=2025)
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "Box 12 code TT is on the W-2 from 2026: there is none to enter for 2025."
    )
    r = _put(client, emp, 50, code="D")
    assert r.status_code == 422
    assert r.json()["detail"].startswith(
        "D is not a W-2 box 12 code an amount is entered for. Use TT;"
    )
    for bad in (-1, "12.345", "lots"):
        assert _put(client, emp, bad).status_code == 422, bad
    assert _put(client, emp, 50, note="x").status_code == 422  # unknown field
    assert _put(client, emp + 99, 50).status_code == 404
    assert client.get("/api/tax-forms/w2-box12?year=99999").status_code == 422
    assert db_session.query(W2Box12Amount).count() == 0
    # a benefit code cannot carry it: it is not a benefit's amount
    r = client.post(
        "/api/benefits/codes",
        json={"code": "OT", "name": "Overtime", "w2_box12_employee": "TT"},
    )
    assert r.status_code == 422 and "TT is not a W-2 box 12 code" in r.text
    assert not set(w2_box12.ENTERED_CODES) & set(w2_box12.BOX12_CODES)


# ---------------------------------------------------------------------------
# The note
# ---------------------------------------------------------------------------
def test_the_note_names_each_employee_with_overtime_and_no_amount(client):
    ann, bea, cal, dot = (_emp(client, n) for n in ("Ann", "Bea", "Cal", "Dot"))
    _run(client, ann, overtime=6, month="03")
    _run(client, ann, overtime=4.5, month="10")
    _run(client, ann, overtime=9, month="11", process=False)  # a draft
    _run(client, bea, overtime=2, doubletime_hours=1)
    _run(client, cal)  # no overtime
    _run(client, dot, overtime=8)
    _ok(_put(client, dot, "212.00"))
    got = _listed(client)
    assert got["year"] == 2026
    assert got["codes"] == [
        {"code": "TT", "label": "Qualified overtime compensation", "from_year": 2026}
    ]
    assert got["notes"] == [NOTE.format("Ann", "10.5"), NOTE.format("Bea", "3")]
    assert [(e["name"], e["overtime_hours"]) for e in got["employees"]] == [
        ("Ann Ortiz", "10.50"),
        ("Bea Ortiz", "3.00"),
        ("Dot Ortiz", "8.00"),
    ]
    # on the employee's own W-2 figures too
    form = _ok(client.post(f"/api/payroll/forms/w2/{ann}?year=2026"))
    assert form["warnings"] == [NOTE.format("Ann", "10.5")]
    for emp in (cal, dot):
        assert "warnings" not in _ok(
            client.post(f"/api/payroll/forms/w2/{emp}?year=2026")
        )
    # another year has none of these paychecks
    assert _listed(client, 2027) == {**got, "year": 2027, "employees": [], "notes": []}


def test_no_note_for_a_year_before_the_code(client, db_session):
    emp = _emp(client)
    _ok(
        client.post(
            "/api/payroll/"
            + str(
                _ok(
                    client.post(
                        "/api/payroll",
                        json={
                            "period_start": "2025-07-01",
                            "period_end": "2025-07-14",
                            "pay_date": "2025-07-17",
                            "stubs": [
                                {"employee_id": emp, "hours": 80, "overtime_hours": 5}
                            ],
                        },
                    )
                )["id"]
            )
            + "/process"
        )
    )
    got = _listed(client, 2025)
    assert got["notes"] == [] and got["employees"][0]["overtime_hours"] == "5.00"
    assert w2_box12.box12_overtime_notes(db_session, 2025) == []


# ---------------------------------------------------------------------------
# Who may enter it, and the audit log
# ---------------------------------------------------------------------------
def _bearer(secret):
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {secret}"
    return c


def _mint(client, label, role, **extra):
    r = client.post("/api/tokens", json={"label": label, "role": role, **extra})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def test_tokens_read_it_with_the_forms_and_write_it_with_payroll(client, db_session):
    emp = _emp(client)
    _run(client, emp, overtime=6)
    _ok(_put(client, emp, 90))
    url = "/api/tax-forms/w2-box12?year=2026"
    plain = _bearer(_mint(client, "plain", "bookkeeper"))
    forms = _bearer(_mint(client, "forms", "readonly", allow_tax_forms=True))
    payroll = _bearer(_mint(client, "payroll", "bookkeeper", allow_payroll=True))
    assert plain.get(url).status_code == 403
    assert _put(plain, emp, 10).status_code == 403
    # "Can read tax forms" reads it, as it reads the W-2's box 12
    assert forms.get(url).content == client.get(url).content
    got = forms.get(f"/api/tax-forms/w2/{emp}?year=2026").json()["box12"]
    assert [(x["code"], D(str(x["amount"]))) for x in got] == [("TT", D("90.00"))]
    assert _put(forms, emp, 10).status_code == 403
    # "Can run payroll" changes it, as it changes the other payroll figures
    assert _ok(_put(payroll, emp, "95.25"))["employees"][0]["amounts"] == {
        "TT": "95.25"
    }
    db_session.expire_all()
    assert db_session.query(W2Box12Amount).one().amount == D("95.25")


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_only_an_administrator_signed_in_reads_or_enters_it(client, db_session, role):
    emp = _emp(client)
    _ok(_put(client, emp, 90))
    word = made_up.password()
    _mk_user(db_session, f"u-{role}", word, role)
    _login_as(client, f"u-{role}", word)
    assert client.get("/api/tax-forms/w2-box12?year=2026").status_code == 403
    assert _put(client, emp, 10).status_code == 403
    db_session.expire_all()
    assert db_session.query(W2Box12Amount).one().amount == D("90.00")


def test_the_audit_log_has_the_amount_before_and_after(client, db_session):
    emp = _emp(client)
    _ok(_put(client, emp, 100))
    _ok(_put(client, emp, "139.13"))
    _ok(_put(client, emp, None))
    db_session.expire_all()
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "w2_box12_amounts")
        .order_by(AuditLog.id)
        .all()
    )
    assert [r.action for r in rows] == ["INSERT", "UPDATE", "DELETE"]
    assert D(str(rows[0].new_values["amount"])) == D("100")
    assert rows[0].new_values["employee_id"] == emp
    assert (rows[0].new_values["year"], rows[0].new_values["code"]) == (2026, "TT")
    assert "amount" in rows[1].changed_fields
    assert D(str(rows[1].old_values["amount"])) == D("100")
    assert D(str(rows[1].new_values["amount"])) == D("139.13")
    assert D(str(rows[2].old_values["amount"])) == D("139.13")
    # payroll's rows: an administrator reads them, no other role does
    listed = _ok(client.get("/api/audit", params={"table_name": "w2_box12_amounts"}))
    assert len(listed) == 3
    word = made_up.password()
    _mk_user(db_session, "books", word, "bookkeeper")
    _login_as(client, "books", word)
    assert (
        client.get("/api/audit", params={"table_name": "w2_box12_amounts"}).json() == []
    )


# ---------------------------------------------------------------------------
# Form history
# ---------------------------------------------------------------------------
def test_form_history_says_an_amount_was_entered_after(client):
    emp = _emp(client)
    plan = _code(client, "PLAN", 100)
    _enroll(client, emp, plan)
    _run(client, emp, overtime=6)

    def generate():
        r = client.get(f"/api/payroll/forms/w2/{emp}/pdf?year=2026")
        assert r.status_code == 200, r.text
        r = client.get("/api/payroll/forms/w3/2026/pdf")
        assert r.status_code == 200, r.text
        got = _ok(client.get("/api/document-audits"))
        rows = got if isinstance(got, list) else next(iter(got.values()))
        return [r["id"] for r in rows[:2]]  # the W-3, then the W-2

    def check(row):
        return _ok(client.get(f"/api/document-audits/{row}/check"))

    w3, w2 = generate()
    assert check(w2)["matches"] and check(w3)["matches"]
    _ok(_put(client, emp, "139.13"))
    body = check(w2)
    assert body["matches"] is True
    assert (
        "Re-figured today the W-2 also has an amount in box 12 under code TT, "
        "entered after it was generated. If it was given to the employee or "
        "filed, check whether a corrected form is needed." in body["message"]
    )
    assert "benefit codes" not in body["message"]
    # the W-3 has no box for it
    body = check(w3)
    assert body["matches"] is True and "box 12" not in body["message"]
    # with a benefit code's box 12 code added since as well
    _ok(
        client.put(f"/api/benefits/codes/{plan['id']}", json={"w2_box12_employee": "D"})
    )
    body = check(w2)
    assert body["matches"] is True
    assert "also has box 12 amounts, from the W-2 box 12 codes" in body["message"]
    assert "It also has an amount under code TT" in body["message"]
    # one generated with the amount, then the amount changed
    w3, w2 = generate()
    assert check(w2)["matches"] and "box 12" not in check(w2)["message"]
    _ok(_put(client, emp, 150))
    body = check(w2)
    assert body["matches"] is False
    assert "or the amount entered for box 12 code TT, changed" in body["message"]
    assert check(w3)["matches"] is True
