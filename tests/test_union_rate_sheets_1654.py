"""Union payroll, piece 1 (#1654): rate sheets.

A company enters each local it works under, the local's classifications
(rows) and funds (columns), and its wage sheet the way the local prints it:
dated, copied forward when the next one arrives, the old one kept for
history. An employee carries a home local and a classification. The
per-union options are named switches, off by default, checked against one
registry in code. Payroll data: an administrator's or a payroll-granted
token's. Behind the Union Payroll switch, off until turned on.

Every local, fund and number here is made up.
"""

import re
import secrets
from datetime import date, time
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.union_payroll import UnionRateSheet
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import features, union_sheets
from app.services.audit_redaction import HR_TABLES
from tests.test_rbac_users import _login_as, _mk_user
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def _ok(r, status=(200, 201)):
    assert r.status_code in ((status,) if isinstance(status, int) else status), r.text
    return r.json()


def _local(client, name="Carpenters Local 100", **extra):
    return _ok(client.post("/api/union/locals", json={"name": name, **extra}))


def _class(client, local_id, name, kind="journeyman", order=10):
    return _ok(
        client.post(
            f"/api/union/locals/{local_id}/classifications",
            json={"name": name, "kind": kind, "sort_order": order},
        )
    )


def _fund(client, local_id, name, **extra):
    return _ok(
        client.post(f"/api/union/locals/{local_id}/funds", json={"name": name, **extra})
    )


def _sheet(client, local_id, start="2027-06-01", **extra):
    body = {"label": f"Sheet {start}", "effective_from": start, **extra}
    return _ok(client.post(f"/api/union/locals/{local_id}/sheets", json=body))


def _book(client):
    """One local: a journeyman, a foreman $3 over, an apprentice at 50%
    stepping to the journeyman after 1,000 hours; a health fund per hour
    and a dues fund that is a percent plus a flat part."""
    loc = _local(client, association_member=True)
    jm = _class(client, loc["id"], "Journeyman", order=10)
    fm = _class(client, loc["id"], "Foreman", "foreman", order=20)
    ap = _class(client, loc["id"], "Apprentice 1", "apprentice", order=30)
    health = _fund(client, loc["id"], "Test Fund", basis="hours_worked")
    dues = _fund(
        client,
        loc["id"],
        "Dues",
        paid_by="member",
        basis="percent_gross",
        percent_includes_vacation=False,
    )
    sheet = _sheet(client, loc["id"])
    grid = {
        "wages": [
            {
                "classification_id": jm["id"],
                "method": "amount",
                "value": "40.00",
                "second_wage": "44.00",
            },
            {
                "classification_id": fm["id"],
                "method": "dollars_over",
                "value": "3.00",
                "base_classification_id": jm["id"],
            },
            {
                "classification_id": ap["id"],
                "method": "percent_of",
                "value": "50",
                "base_classification_id": jm["id"],
                "advance_after_hours": "1000",
                "advance_to_classification_id": jm["id"],
            },
        ],
        "cells": [
            {"fund_id": health["id"], "rate": "10.0000"},
            {"fund_id": health["id"], "classification_id": ap["id"], "rate": "5.0000"},
            {"fund_id": dues["id"], "rate": "2.5000", "flat_amount": "0.2500"},
            {
                "fund_id": dues["id"],
                "classification_id": fm["id"],
                "rate": "2.5000",
                "at_overtime_multiplier": True,
            },
        ],
    }
    sheet = _ok(client.put(f"/api/union/sheets/{sheet['id']}/grid", json=grid))
    return {
        "local": loc,
        "jm": jm,
        "fm": fm,
        "ap": ap,
        "health": health,
        "dues": dues,
        "sheet": sheet,
    }


# ── the options registry ─────────────────────────────────────────────────


def test_every_option_is_off_until_set_and_checked_against_one_registry():
    assert union_sheets.clean_options(None) == {}
    assert union_sheets.clean_options({}) == {}
    assert (
        union_sheets.clean_options(
            {"round_partial_hours": False, "daily_minimum_hours": None}
        )
        == {}
    )
    got = union_sheets.clean_options(
        {
            "round_partial_hours": True,
            "no_contribution_hours": True,
            "apprentice_advance_by_hours": True,
            "daily_minimum_hours": 4,
            "overtime_rule": {
                "daily_after_hours": 8,
                "weekly_after_hours": 40,
                "overtime_multiplier": 1.5,
                "saturday_multiplier": 1.5,
                "sunday_holiday_multiplier": 2,
            },
        }
    )
    assert got["daily_minimum_hours"] == 4.0
    assert got["overtime_rule"]["sunday_holiday_multiplier"] == 2.0
    with pytest.raises(union_sheets.SheetProblem, match="is not an option a sheet has"):
        union_sheets.clean_options({"made_up": True})
    with pytest.raises(union_sheets.SheetProblem, match="must be from 0.25 to 24"):
        union_sheets.clean_options({"daily_minimum_hours": 25})
    with pytest.raises(union_sheets.SheetProblem, match="on \\(true\\) or off"):
        union_sheets.clean_options({"round_partial_hours": "yes"})
    with pytest.raises(union_sheets.SheetProblem, match="is not part of the overtime"):
        union_sheets.clean_options({"overtime_rule": {"monday_multiplier": 2}})
    with pytest.raises(union_sheets.SheetProblem, match="Saturday multiplier must be"):
        union_sheets.clean_options({"overtime_rule": {"saturday_multiplier": 9}})


def test_the_page_reads_the_registry_and_a_sheet_keeps_its_options(client):
    reg = _ok(client.get("/api/union/options"))["options"]
    keys = [o["key"] for o in reg]
    assert keys == [o.key for o in union_sheets.SHEET_OPTIONS]
    assert {"round_partial_hours", "daily_minimum_hours", "overtime_rule"} <= set(keys)
    loc = _local(client)
    s = _sheet(client, loc["id"])
    assert s["options"] == {}
    s = _ok(
        client.put(
            f"/api/union/sheets/{s['id']}",
            json={"options": {"daily_minimum_hours": 4, "round_partial_hours": True}},
        )
    )
    assert s["options"] == {"daily_minimum_hours": 4.0, "round_partial_hours": True}
    r = client.put(f"/api/union/sheets/{s['id']}", json={"options": {"x": True}})
    assert r.status_code == 422
    assert '"x" is not an option a sheet has' in r.json()["detail"]
    # a header change leaves the options alone
    s = _ok(client.put(f"/api/union/sheets/{s['id']}", json={"counties": "North"}))
    assert s["options"]["daily_minimum_hours"] == 4.0


# ── locals, classifications, funds ──────────────────────────────────────


def test_locals_classifications_and_funds_are_entered_and_refused_in_words(client):
    loc = _local(client, union_name="Test Union", local_number="100", trade="Carpentry")
    assert loc["association_member"] is False and loc["is_active"] is True
    r = client.post("/api/union/locals", json={"name": "Carpenters Local 100"})
    assert r.status_code == 409
    assert (
        r.json()["detail"] == "A local named Carpenters Local 100 is already on file."
    )
    r = client.post("/api/union/locals", json={"name": "  "})
    assert r.status_code == 422
    jm = _class(client, loc["id"], "Journeyman")
    r = client.post(
        f"/api/union/locals/{loc['id']}/classifications", json={"name": "Journeyman"}
    )
    assert r.status_code == 409
    r = client.post(
        f"/api/union/locals/{loc['id']}/classifications",
        json={"name": "Helper", "kind": "helper"},
    )
    assert r.status_code == 422
    assert (
        "kind must be journeyman, foreman, general_foreman, apprentice or other"
        in r.text
    )
    r = client.post(
        f"/api/union/locals/{loc['id']}/funds", json={"name": "X", "basis": "per_day"}
    )
    assert r.status_code == 422
    assert "What a fund is charged on must be" in r.text
    r = client.post(
        f"/api/union/locals/{loc['id']}/funds", json={"name": "X", "vendor_id": 99999}
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "The fund office chosen is not a vendor on file."
    office = _ok(client.post("/api/vendors", json={"name": "Test Fund Office"}))
    f1 = _fund(client, loc["id"], "Pension", vendor_id=office["id"])
    f2 = _fund(client, loc["id"], "Annuity", vendor_id=office["id"])
    assert f1["vendor_name"] == f2["vendor_name"] == "Test Fund Office"
    detail = _ok(client.get(f"/api/union/locals/{loc['id']}"))
    assert [c["name"] for c in detail["classifications"]] == ["Journeyman"]
    assert [f["name"] for f in detail["funds"]] == ["Pension", "Annuity"]
    # rename and deactivate
    _ok(client.put(f"/api/union/classifications/{jm['id']}", json={"name": "JW"}))
    _ok(client.put(f"/api/union/funds/{f2['id']}", json={"is_active": False}))
    r = client.put(f"/api/union/locals/{loc['id']}", json={"name": None})
    assert r.status_code == 422


# ── wages ───────────────────────────────────────────────────────────────


def test_each_wage_resolves_to_dollars_through_its_base(client):
    b = _book(client)
    got = {r["classification_id"]: r for r in b["sheet"]["resolved"]}
    assert got[b["jm"]["id"]] == {
        "classification_id": b["jm"]["id"],
        "wage": 40.0,
        "second_wage": 44.0,
    }
    assert got[b["fm"]["id"]]["wage"] == 43.0
    assert got[b["fm"]["id"]]["second_wage"] == 47.0  # follows the base's
    assert got[b["ap"]["id"]]["wage"] == 20.0
    assert got[b["ap"]["id"]]["second_wage"] == 22.0
    assert _ok(client.get(f"/api/union/sheets/{b['sheet']['id']}/resolve")) == list(
        got.values()
    )
    ap_row = next(
        w for w in b["sheet"]["wages"] if w["classification_id"] == b["ap"]["id"]
    )
    assert ap_row["advance_after_hours"] == 1000.0
    assert ap_row["advance_to_classification_id"] == b["jm"]["id"]


def test_the_server_function_resolves_one_wage(client, db_session):
    b = _book(client)
    sheet = db_session.get(UnionRateSheet, b["sheet"]["id"])
    assert union_sheets.resolve_wage(db_session, sheet, b["fm"]["id"]) == Decimal(
        "43.00"
    )
    assert union_sheets.resolve_wage(
        db_session, sheet, b["ap"]["id"], second=True
    ) == Decimal("22.00")
    other = _class(client, b["local"]["id"], "Helper", "other")
    assert union_sheets.resolve_wage(db_session, sheet, other["id"]) is None


def test_a_circle_of_wages_is_refused_and_the_grid_is_left_as_it_was(client):
    b = _book(client)
    sid = b["sheet"]["id"]
    loop = {
        "wages": [
            {
                "classification_id": b["jm"]["id"],
                "method": "percent_of",
                "value": "100",
                "base_classification_id": b["ap"]["id"],
            },
            {
                "classification_id": b["ap"]["id"],
                "method": "dollars_over",
                "value": "1",
                "base_classification_id": b["fm"]["id"],
            },
            {
                "classification_id": b["fm"]["id"],
                "method": "dollars_over",
                "value": "3",
                "base_classification_id": b["jm"]["id"],
            },
        ],
        "cells": [],
    }
    r = client.put(f"/api/union/sheets/{sid}/grid", json=loop)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail.startswith("These wages are figured from each other in a circle: ")
    assert "Journeyman" in detail and "Foreman" in detail and "Apprentice 1" in detail
    assert detail.endswith("One of them needs an amount of its own.")
    kept = _ok(client.get(f"/api/union/sheets/{sid}"))
    assert len(kept["wages"]) == 3 and len(kept["cells"]) == 4
    assert kept["resolve_problem"] is None


def test_a_grid_that_cannot_stand_is_refused_in_words(client):
    b = _book(client)
    sid = b["sheet"]["id"]

    def put(wages, cells=()):
        r = client.put(
            f"/api/union/sheets/{sid}/grid", json={"wages": wages, "cells": list(cells)}
        )
        assert r.status_code == 422, r.text
        d = r.json()["detail"]
        return d if isinstance(d, str) else " ".join(e["msg"] for e in d)

    jm, fm = b["jm"]["id"], b["fm"]["id"]
    assert put(
        [
            {
                "classification_id": fm,
                "method": "dollars_over",
                "value": "3",
                "base_classification_id": jm,
            }
        ]
    ) == (
        "Journeyman has no wage on this sheet, and another classification is "
        "figured from it."
    )
    assert "choose which" in put(
        [{"classification_id": fm, "method": "percent_of", "value": "80"}]
    )
    assert "figured from itself" in put(
        [
            {
                "classification_id": jm,
                "method": "dollars_over",
                "value": "1",
                "base_classification_id": jm,
            }
        ]
    )
    assert "both the hours and the classification" in put(
        [
            {
                "classification_id": jm,
                "method": "amount",
                "value": "40",
                "advance_after_hours": "100",
            }
        ]
    )
    assert "whole cents" in put(
        [{"classification_id": jm, "method": "amount", "value": "40.125"}]
    )
    assert "at most 200" in put(
        [
            {
                "classification_id": jm,
                "method": "percent_of",
                "value": "250",
                "base_classification_id": fm,
            }
        ]
    )
    assert "two rates for every classification" in put(
        [],
        [
            {"fund_id": b["health"]["id"], "rate": "1"},
            {"fund_id": b["health"]["id"], "rate": "2"},
        ],
    )
    assert "can't be over 100" in put([], [{"fund_id": b["dues"]["id"], "rate": "101"}])
    assert "at most 4 decimal places" in put(
        [], [{"fund_id": b["health"]["id"], "rate": "1.23456"}]
    )
    other = _local(client, "Electricians Local 200")
    stranger = _class(client, other["id"], "Wireman")
    assert "not one of this local's classifications" in put(
        [{"classification_id": stranger["id"], "method": "amount", "value": "40"}]
    )


def test_a_cell_falls_back_to_the_funds_default_and_zero_is_none(client, db_session):
    b = _book(client)
    sheet = db_session.get(UnionRateSheet, b["sheet"]["id"])
    health = b["health"]["id"]
    assert union_sheets.fund_cell(sheet, health, b["jm"]["id"]).rate == Decimal("10")
    assert union_sheets.fund_cell(sheet, health, b["ap"]["id"]).rate == Decimal("5")
    dues = union_sheets.fund_cell(sheet, b["dues"]["id"], b["fm"]["id"])
    assert dues.at_overtime_multiplier is True
    two_part = union_sheets.fund_cell(sheet, b["dues"]["id"], b["jm"]["id"])
    assert (two_part.rate, two_part.flat_amount) == (Decimal("2.5"), Decimal("0.25"))
    # a zero rate for one classification means none for it
    cells = [
        {"fund_id": health, "rate": "10"},
        {"fund_id": health, "classification_id": b["ap"]["id"], "rate": "0"},
    ]
    wages = [
        {
            k: w[k]
            for k in (
                "classification_id",
                "method",
                "value",
                "base_classification_id",
                "second_wage",
                "advance_after_hours",
                "advance_to_classification_id",
            )
        }
        for w in b["sheet"]["wages"]
    ]
    _ok(
        client.put(
            f"/api/union/sheets/{sheet.id}/grid", json={"wages": wages, "cells": cells}
        )
    )
    db_session.expire_all()
    sheet = db_session.get(UnionRateSheet, b["sheet"]["id"])
    assert union_sheets.fund_cell(sheet, health, b["ap"]["id"]) is None
    assert union_sheets.fund_cell(sheet, b["dues"]["id"], b["jm"]["id"]) is None


# ── dates: copy forward and in force ────────────────────────────────────


def test_copy_forward_copies_everything_and_ends_the_old_sheet_the_day_before(
    client, db_session
):
    b = _book(client)
    sid = b["sheet"]["id"]
    _ok(
        client.put(
            f"/api/union/sheets/{sid}",
            json={"options": {"daily_minimum_hours": 4}, "counties": "North"},
        )
    )
    _ok(
        client.put(
            f"/api/union/sheets/{sid}/extras",
            json=[
                {
                    "name": "Height premium",
                    "kind": "premium_per_hour",
                    "amount": "1.50",
                },
                {
                    "name": "Parking",
                    "kind": "daily_allowance",
                    "amount": "10",
                    "taxable": False,
                },
            ],
        )
    )
    new = _ok(
        client.post(
            f"/api/union/sheets/{sid}/copy-forward",
            json={"effective_from": "2028-06-01", "label": "June 2028"},
        ),
        201,
    )
    old = _ok(client.get(f"/api/union/sheets/{sid}"))
    assert old["effective_to"] == "2028-05-31"
    assert new["effective_from"] == "2028-06-01" and new["effective_to"] is None
    assert new["label"] == "June 2028" and new["counties"] == "North"
    assert new["options"] == {"daily_minimum_hours": 4.0}
    strip = lambda rows: sorted(  # noqa: E731
        repr(sorted((k, v) for k, v in r.items() if k != "id")) for r in rows
    )
    assert strip(new["wages"]) == strip(old["wages"])
    assert strip(new["cells"]) == strip(old["cells"])
    assert strip(new["extras"]) == strip(old["extras"])
    assert new["resolved"] == old["resolved"]
    # the new one changes on its own
    _ok(client.put(f"/api/union/sheets/{new['id']}/extras", json=[]))
    assert len(_ok(client.get(f"/api/union/sheets/{sid}"))["extras"]) == 2

    # in force: each sheet on its own dates, none before the first
    lid = b["local"]["id"]

    def on(d):
        return client.get(f"/api/union/locals/{lid}/in-force?on={d}").json()

    assert on("2027-05-31") is None
    assert on("2027-06-01")["id"] == sid
    assert on("2028-05-31")["id"] == sid
    assert on("2028-06-01")["id"] == new["id"]
    assert on("2031-01-01")["id"] == new["id"]
    assert union_sheets.sheet_in_force(db_session, lid, date(2028, 1, 1)).id == sid


def test_copy_forward_keeps_an_earlier_end_and_refuses_going_backward(client):
    loc = _local(client)
    s = _sheet(client, loc["id"], effective_to="2027-12-31")
    _ok(
        client.post(
            f"/api/union/sheets/{s['id']}/copy-forward",
            json={"effective_from": "2028-06-01"},
        ),
        201,
    )
    assert (
        _ok(client.get(f"/api/union/sheets/{s['id']}"))["effective_to"] == "2027-12-31"
    )
    r = client.post(
        f"/api/union/sheets/{s['id']}/copy-forward",
        json={"effective_from": "2027-01-01"},
    )
    assert r.status_code == 422
    assert r.json()["detail"].startswith("The new sheet must start after the one")
    # a date another sheet already holds is refused and nothing changes
    r = client.post(
        f"/api/union/sheets/{s['id']}/copy-forward",
        json={"effective_from": "2028-06-01"},
    )
    assert r.status_code == 422
    assert "overlap" in r.json()["detail"]
    assert (
        _ok(client.get(f"/api/union/sheets/{s['id']}"))["effective_to"] == "2027-12-31"
    )


def test_a_sheet_that_starts_at_an_hour_takes_over_that_day(client, db_session):
    loc = _local(client)
    first = _sheet(client, loc["id"])
    new = _ok(
        client.post(
            f"/api/union/sheets/{first['id']}/copy-forward",
            json={"effective_from": "2028-06-07", "effective_from_time": "07:00"},
        ),
        201,
    )
    assert (
        _ok(client.get(f"/api/union/sheets/{first['id']}"))["effective_to"]
        == "2028-06-07"
    )
    lid = loc["id"]
    day = date(2028, 6, 7)
    at = union_sheets.sheet_in_force
    assert at(db_session, lid, day, time(6, 59)).id == first["id"]
    assert at(db_session, lid, day, time(7, 0)).id == new["id"]
    assert at(db_session, lid, day).id == new["id"]
    assert at(db_session, lid, date(2028, 6, 6), time(23, 0)).id == first["id"]
    r = client.get(f"/api/union/locals/{lid}/in-force?on=2028-06-07&at=06:30")
    assert r.json()["id"] == first["id"]


def test_overlapping_sheets_are_refused_and_a_deleted_sheet_hands_back_its_dates(
    client,
):
    loc = _local(client)
    a = _sheet(client, loc["id"], "2027-06-01")
    r = client.post(
        f"/api/union/locals/{loc['id']}/sheets",
        json={"label": "Twin", "effective_from": "2027-09-01"},
    )
    assert r.status_code == 422
    assert r.json()["detail"].startswith(
        'These dates overlap the sheet "Sheet 2027-06-01", in force from 2027-06-01 with no end.'
    )
    r = client.post(
        f"/api/union/locals/{loc['id']}/sheets",
        json={
            "label": "Bad",
            "effective_from": "2026-06-01",
            "effective_to": "2026-01-01",
        },
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "A sheet can't end before it starts."
    b = _ok(
        client.post(
            f"/api/union/sheets/{a['id']}/copy-forward",
            json={"effective_from": "2028-06-01"},
        ),
        201,
    )
    _ok(client.delete(f"/api/union/sheets/{b['id']}"))
    assert _ok(client.get(f"/api/union/sheets/{a['id']}"))["effective_to"] is None


# ── deletes refused while in use ────────────────────────────────────────


def test_a_local_classification_or_fund_in_use_is_kept_and_can_be_deactivated(client):
    b = _book(client)
    lid = b["local"]["id"]
    r = client.delete(f"/api/union/locals/{lid}")
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "Carpenters Local 100 can't be deleted: 1 rate sheet is entered for it. "
        "Mark it inactive instead; it stays for history."
    )
    r = client.delete(f"/api/union/classifications/{b['jm']['id']}")
    assert r.status_code == 409
    assert "a rate sheet gives it a wage or a fund rate" in r.json()["detail"]
    r = client.delete(f"/api/union/funds/{b['health']['id']}")
    assert r.status_code == 409
    assert r.json()["detail"].startswith("Test Fund can't be deleted: a rate sheet")
    assert (
        _ok(
            client.put(
                f"/api/union/funds/{b['health']['id']}", json={"is_active": False}
            )
        )["is_active"]
        is False
    )
    assert (
        _ok(client.put(f"/api/union/locals/{lid}", json={"is_active": False}))[
            "is_active"
        ]
        is False
    )
    # an employee keeps a classification in use
    spare = _class(client, lid, "Spare")
    emp = _ok(
        client.post(
            "/api/employees",
            json={
                "first_name": "Pat",
                "last_name": "Example",
                "union_classification_id": spare["id"],
            },
        )
    )
    r = client.delete(f"/api/union/classifications/{spare['id']}")
    assert r.status_code == 409
    assert "1 employee works in it" in r.json()["detail"]
    _ok(
        client.put(
            f"/api/employees/{emp['id']}", json={"union_classification_id": None}
        )
    )
    _ok(client.delete(f"/api/union/classifications/{spare['id']}"))
    # a local with nothing in it goes
    empty = _local(client, "Painters Local 300")
    _class(client, empty["id"], "Painter")
    _ok(client.delete(f"/api/union/locals/{empty['id']}"))
    assert client.get(f"/api/union/locals/{empty['id']}").status_code == 404


# ── the employee's home local and classification ─────────────────────────


def test_an_employee_carries_a_home_local_and_classification(client, db_session):
    b = _book(client)
    lid, jm = b["local"]["id"], b["jm"]["id"]
    # a classification alone brings its local
    emp = _ok(
        client.post(
            "/api/employees",
            json={
                "first_name": "Pat",
                "last_name": "Example",
                "union_classification_id": jm,
            },
        )
    )
    assert (emp["union_local_id"], emp["union_classification_id"]) == (lid, jm)
    assert _ok(client.get(f"/api/union/locals/{lid}"))["member_count"] == 1
    other = _local(client, "Electricians Local 200")
    wireman = _class(client, other["id"], "Wireman")
    r = client.put(f"/api/employees/{emp['id']}", json={"union_local_id": other["id"]})
    assert r.status_code == 422
    assert r.json()["detail"].startswith(
        "Journeyman is a classification of another local."
    )
    _ok(
        client.put(
            f"/api/employees/{emp['id']}",
            json={
                "union_local_id": other["id"],
                "union_classification_id": wireman["id"],
            },
        )
    )
    r = client.put(f"/api/employees/{emp['id']}", json={"union_local_id": 99999})
    assert r.status_code == 422
    # a bookkeeper's directory leaves them out, as it does the pay rate
    word = secrets.token_urlsafe(16)
    _mk_user(db_session, "keeper", word, ROLE_BOOKKEEPER)
    _login_as(client, "keeper", word)
    seen = client.get(f"/api/employees/{emp['id']}").json()
    assert seen["union_local_id"] is None and seen["union_classification_id"] is None


# ── who may reach it ────────────────────────────────────────────────────


def test_only_an_administrator_or_a_payroll_token_reaches_it(client, db_session):
    loc = _local(client)
    paths = [
        "/api/union/locals",
        f"/api/union/locals/{loc['id']}",
        "/api/union/options",
    ]
    tok = client.post(
        "/api/tokens",
        json={"label": "payroll-agent", "role": "bookkeeper", "allow_payroll": True},
    ).json()
    plain = client.post(
        "/api/tokens", json={"label": "books-agent", "role": "bookkeeper"}
    ).json()
    for role in (ROLE_READONLY, ROLE_BOOKKEEPER, ROLE_ACCOUNTANT):
        word = secrets.token_urlsafe(16)
        _mk_user(db_session, f"u-{role}", word, role)
        _login_as(client, f"u-{role}", word)
        for p in paths:
            assert client.get(p).status_code == 403, (role, p)
        r = client.post("/api/union/locals", json={"name": "Not Allowed"})
        assert r.status_code == 403, role
    granted = TestClient(app)
    granted.headers["Authorization"] = f"Bearer {tok['token']}"
    for p in paths:
        assert granted.get(p).status_code == 200, p
    assert (
        granted.post("/api/union/locals", json={"name": "Via Token"}).status_code == 201
    )
    refused = TestClient(app)
    refused.headers["Authorization"] = f"Bearer {plain['token']}"
    assert refused.get("/api/union/locals").status_code == 403


def test_the_audit_log_keeps_union_rows_for_an_administrator():
    for table in (
        "union_locals",
        "union_classifications",
        "union_funds",
        "union_rate_sheets",
        "union_wage_rows",
        "union_fund_rates",
        "union_sheet_extras",
    ):
        assert table in HR_TABLES, table


# ── the switch ──────────────────────────────────────────────────────────


def test_union_payroll_is_off_until_turned_on_even_for_a_contractor(client):
    status = {
        f["key"]: f for f in client.get("/api/settings/features").json()["features"]
    }
    assert status["union_payroll"]["on"] is False
    assert features.BY_KEY["union_payroll"].construction_why is None
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    status = {
        f["key"]: f for f in client.get("/api/settings/features").json()["features"]
    }
    assert status["union_payroll"]["on"] is False
    _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    _local(client)
    status = {
        f["key"]: f for f in client.get("/api/settings/features").json()["features"]
    }
    assert status["union_payroll"]["on"] is True
    assert status["union_payroll"]["why_not"] is None
    assert status["union_payroll"]["note"].startswith("1 union local stays as entered")
    r = _ok(client.put("/api/settings", json={"feature_union_payroll": "false"}))
    assert r["feature_notes"][0].startswith("1 union local stays as entered")
    # off hides nothing from the API
    assert len(_ok(client.get("/api/union/locals"))) == 1


# ── docs and the migration ──────────────────────────────────────────────


def test_the_docs_say_it():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = changelog[
        changelog.index("### Unreleased") : changelog.index("### v2.33.0")
    ]
    paragraphs = unreleased.split("\n\n")
    # union payroll is one entry, told in the order a company meets it
    first = paragraphs.index(
        next(x for x in paragraphs if x.startswith("**Union Payroll (#1654).**"))
    )
    parts = [x.split(".*", 1)[0] for x in paragraphs[first + 1 : first + 8]]
    assert parts == [
        "*Employees and time",
        "*Pay runs",
        "*Pay stubs",
        "*Fund reports and paying the fund office",
        "*The labor rate sheet",
        "*Certified payroll and prevailing wage",
        "*Social Security numbers",
    ]
    assert not any(x.startswith("**Union Payroll:") for x in paragraphs)
    feats = (ROOT / "docs/features.md").read_text(encoding="utf-8")
    entry = feats[feats.index("- **Union Payroll** (#1654) — ") :]
    heads = re.findall(r"\n  - \*\*([^*]+)\*\* — ", entry.split("\n- ", 1)[0])
    assert heads == [
        "Locals and rate sheets",
        "Employees",
        "Time",
        "Pay runs and the sheet's options",
        "Pay stubs",
        "Fund reports and paying the fund office",
        "The labor rate sheet",
        "Certified payroll and prevailing wage",
        "Social Security numbers",
    ]
    assert "piece" not in entry.split("\n- ", 1)[0]
    assert "| `/api/union` |" in feats


REVISION = "16742564bf34"
BELOW = "a1569c3e7d2b"
UNION_TABLES = {
    "union_locals",
    "union_classifications",
    "union_funds",
    "union_rate_sheets",
    "union_wage_rows",
    "union_fund_rates",
    "union_sheet_extras",
}


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO employees (id, first_name, last_name, is_active)"
                    " VALUES (1, 'Pat', 'Example', true)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert UNION_TABLES <= set(insp.get_table_names())
        cols = {c["name"] for c in insp.get_columns("employees")}
        assert {"union_local_id", "union_classification_id"} <= cols
        referred = {f["referred_table"] for f in insp.get_foreign_keys("employees")}
        assert {"union_locals", "union_classifications"} <= referred
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO union_locals (id, name, association_member, is_active)"
                    " VALUES (1, 'Carpenters Local 100', false, true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO union_classifications (id, local_id, name, kind,"
                    " sort_order, is_active) VALUES (1, 1, 'Journeyman', 'journeyman',"
                    " 10, true)"
                )
            )
            conn.execute(
                sa.text(
                    "UPDATE employees SET union_local_id = 1, union_classification_id = 1"
                )
            )
            assert conn.execute(
                sa.text("SELECT first_name, union_local_id FROM employees")
            ).fetchall() == [("Pat", 1)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        insp = sa.inspect(engine)
        assert not UNION_TABLES & set(insp.get_table_names())
        cols = {c["name"] for c in insp.get_columns("employees")}
        assert not {"union_local_id", "union_classification_id"} & cols
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT first_name FROM employees")
            ).fetchall() == [("Pat",)]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_is_the_head():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW
    # the full Social Security number (ef0e37ee346e) sits on this one
    assert script.get_revision("ef0e37ee346e").down_revision == REVISION


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "union.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
