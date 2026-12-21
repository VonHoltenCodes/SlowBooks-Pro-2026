"""Union payroll, piece 4 (#1654): the labor rate sheet for change orders.

A general contractor asks for the loaded hourly rate a subcontractor bills
for extra work, by classification, at straight time (ST), time and a half
(OT) and double time (DT). It is figured from a local's rate sheet and one
of the company's own burden setups; see app/services/union_labor_rate.py.

Every local, fund, rate and name here is made up, with round numbers, and
every expected amount is worked by hand in the comments. No employee is
involved.
"""

import csv
import io
import secrets
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.models.union_payroll import UnionLaborRateSetup
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import union_labor_rate as ulr
from app.services.audit_redaction import HR_TABLES
from tests.test_rbac_users import _login_as, _mk_user

ROOT = Path(__file__).resolve().parents[1]
D = Decimal
BASE = "/api/union/labor-rate"


def _ok(r, status=(200, 201)):
    assert r.status_code in ((status,) if isinstance(status, int) else status), r.text
    return r.json()


def _post(client, url, body):
    return _ok(client.post(url, json=body))


def book(client, association=False):
    """Test Local 30: Journeyman $40.00, Foreman $5.00 over the journeyman
    ($45.00), Apprentice 50% of the journeyman ($20.00). Funds:
      Health      employer, hours worked, $10.00
      Pension     employer, hours paid, $2.00
      Annuity     employer, 5% of gross, foreman premium left out,
                  vacation counted
      Training    employer, 1% of the straight-time rate, vacation not
                  counted
      Industry    employer, hours worked, $0.50, the journeyman's cell only,
                  charged at the overtime multiplier
      Vacation    taxed then deducted, hours worked, $3.00
      Dues        member, 2% of gross (never on the sheet)
      Assessment  employer, flat monthly, $25.00 (a note, not a line)
      Promotion   employer, hours worked, $0.10, association members only
    """
    _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    lid = _post(client, "/api/union/locals", {"name": "Test Local 30"})["id"]
    _ok(
        client.put(
            f"/api/union/locals/{lid}",
            json={
                "union_name": "Example Trades Union",
                "local_number": "30",
                "trade": "Example Trade",
                "association_member": association,
            },
        )
    )
    cls = {}
    for name, kind, order in (
        ("Journeyman", "journeyman", 10),
        ("Foreman", "foreman", 20),
        ("Apprentice", "apprentice", 30),
    ):
        cls[name] = _post(
            client,
            f"/api/union/locals/{lid}/classifications",
            {"name": name, "kind": kind, "sort_order": order},
        )["id"]
    specs = [
        ("Health", "employer", "hours_worked", {}),
        ("Pension", "employer", "hours_paid", {}),
        (
            "Annuity",
            "employer",
            "percent_gross",
            {"percent_includes_foreman_premium": False},
        ),
        (
            "Training",
            "employer",
            "percent_straight_rate",
            {"percent_includes_vacation": False},
        ),
        ("Industry", "employer", "hours_worked", {}),
        ("Vacation", "taxed_then_deducted", "hours_worked", {}),
        ("Dues", "member", "percent_gross", {}),
        ("Assessment", "employer", "flat_monthly", {}),
        ("Promotion", "employer", "hours_worked", {"association_only": True}),
    ]
    funds = {}
    for i, (name, paid_by, basis, extra) in enumerate(specs):
        funds[name] = _post(
            client,
            f"/api/union/locals/{lid}/funds",
            {
                "name": name,
                "paid_by": paid_by,
                "basis": basis,
                "sort_order": (i + 1) * 10,
                **extra,
            },
        )["id"]
    sheet = _post(
        client,
        f"/api/union/locals/{lid}/sheets",
        {"label": "Test Sheet A", "effective_from": "2026-06-01"},
    )
    jm = cls["Journeyman"]
    wages = [
        {"classification_id": jm, "method": "amount", "value": "40"},
        {
            "classification_id": cls["Foreman"],
            "method": "dollars_over",
            "value": "5",
            "base_classification_id": jm,
        },
        {
            "classification_id": cls["Apprentice"],
            "method": "percent_of",
            "value": "50",
            "base_classification_id": jm,
        },
    ]
    cells = [
        {"fund_id": funds["Health"], "rate": "10"},
        {"fund_id": funds["Pension"], "rate": "2"},
        {"fund_id": funds["Annuity"], "rate": "5"},
        {"fund_id": funds["Training"], "rate": "1"},
        {
            "fund_id": funds["Industry"],
            "classification_id": jm,
            "rate": "0.5",
            "at_overtime_multiplier": True,
        },
        {"fund_id": funds["Vacation"], "rate": "3"},
        {"fund_id": funds["Dues"], "rate": "2"},
        {"fund_id": funds["Assessment"], "rate": "25"},
        {"fund_id": funds["Promotion"], "rate": "0.1"},
    ]
    _ok(
        client.put(
            f"/api/union/sheets/{sheet['id']}/grid",
            json={"wages": wages, "cells": cells},
        )
    )
    return {"local": lid, "sheet": sheet["id"], "classes": cls, "funds": funds}


def setup_body(b, **over):
    """Social Security 6.2%, Medicare 1.45%, FUTA 0.6%, SUTA 2%; workers'
    compensation 10% of straight-time wages, the apprentice 5% (class
    1000); liability 2% of wages and fringes; Small tools $1.00/hr, the
    same in every column; Safety 1% of the subtotal so far, scaling;
    overhead 10%; profit 10% of subtotal and overhead."""
    body = {
        "name": "Test Contractor A",
        "prepared_for": "Example General Contractor",
        "ss_percent": "6.2",
        "medicare_percent": "1.45",
        "futa_percent": "0.6",
        "suta_percent": "2",
        "wc_percent": "10",
        "wc_overrides": [
            {
                "classification_id": b["classes"]["Apprentice"],
                "percent": "5",
                "code": "1000",
            }
        ],
        "gl_percent": "2",
        "gl_base": "wages_fringes",
        "extra_lines": [
            {"name": "Small tools", "kind": "per_hour", "amount": "1"},
            {
                "name": "Safety",
                "kind": "percent",
                "amount": "1",
                "base": "subtotal",
                "scales": True,
            },
        ],
        "overhead_percent": "10",
        "profit_percent": "10",
        "profit_base": "subtotal_overhead",
    }
    body.update(over)
    return body


def _sheet(client, b, setup_id=None, **params):
    q = {"sheet_id": b["sheet"], **params}
    if setup_id is not None:
        q["setup_id"] = setup_id
    return _ok(client.get(BASE, params=q))


def _lines(block):
    return {
        ln["label"]: [D(str(a)).quantize(D("0.01")) for a in ln["amounts"]]
        for ln in block["lines"]
    }


def _blocks(rep):
    return {b["classification"]: b for b in rep["blocks"]}


def _m(*xs):
    return [D(x) for x in xs]


# ── the arithmetic, line by line ────────────────────────────────────────


def test_the_journeyman_line_by_line(client):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    rep = _sheet(client, b, setup["id"])
    jm = _blocks(rep)["Journeyman"]
    got = _lines(jm)
    # Base wage $40.00 x 1, 1.5, 2
    assert got["Base wage"] == _m("40.00", "60.00", "80.00")
    # Vacation: taxed then deducted, $3.00 per hour worked: a wage line
    # under the base wage, the same in every column
    assert got["Vacation"] == _m("3.00", "3.00", "3.00")
    # taxable wage: 43.00, 63.00, 83.00
    # Health, per hour worked: the same dollars in all three
    assert got["Health"] == _m("10.00", "10.00", "10.00")
    # Pension, per hour paid: 2 x 1, 1.5, 2
    assert got["Pension"] == _m("2.00", "3.00", "4.00")
    # Annuity, 5% of gross with vacation counted: 5% of 43, 63, 83
    assert got["Annuity"] == _m("2.15", "3.15", "4.15")
    # Training, 1% of the straight-time rate (no vacation): 1% of 40, flat
    assert got["Training"] == _m("0.40", "0.40", "0.40")
    # Industry, the journeyman's cell at the overtime multiplier: 0.50 x m
    assert got["Industry"] == _m("0.50", "0.75", "1.00")
    # fringes: ST 10+2+2.15+0.40+0.50 = 15.05; OT 10+3+3.15+0.40+0.75 =
    # 17.30; DT 10+4+4.15+0.40+1.00 = 19.55
    # Social Security 6.2% of 43, 63, 83 = 2.666, 3.906, 5.146
    assert got["Social Security"] == _m("2.67", "3.91", "5.15")
    # Medicare 1.45% = 0.6235, 0.9135, 1.2035
    assert got["Medicare"] == _m("0.62", "0.91", "1.20")
    # FUTA 0.6% = 0.258, 0.378, 0.498
    assert got["Federal unemployment (FUTA)"] == _m("0.26", "0.38", "0.50")
    # SUTA 2% = 0.86, 1.26, 1.66
    assert got["State unemployment (SUTA)"] == _m("0.86", "1.26", "1.66")
    # workers' compensation 10% of the straight-time taxable wage (43), the
    # overtime premium left out: the same dollars in all three
    assert got["Workers' compensation"] == _m("4.30", "4.30", "4.30")
    # liability 2% of wages and fringes: 58.05, 80.30, 102.55 = 1.161,
    # 1.606, 2.051
    assert got["General liability insurance"] == _m("1.16", "1.61", "2.05")
    # Small tools $1.00 an hour, not scaled
    assert got["Small tools"] == _m("1.00", "1.00", "1.00")
    # the subtotal so far: ST 40+3+15.05+2.67+0.62+0.26+0.86+4.30+1.16+1 =
    # 68.92; OT 60+3+17.30+3.91+0.91+0.38+1.26+4.30+1.61+1 = 93.67; DT
    # 80+3+19.55+5.15+1.20+0.50+1.66+4.30+2.05+1 = 118.41
    # Safety 1% of that, scaling: 0.6892, 0.9367, 1.1841
    assert got["Safety"] == _m("0.69", "0.94", "1.18")
    assert got["Subtotal (cost)"] == _m("69.61", "94.61", "119.59")
    # overhead 10% of the subtotal: 6.961, 9.461, 11.959
    assert got["Overhead"] == _m("6.96", "9.46", "11.96")
    # profit 10% of subtotal + overhead: 76.57, 104.07, 131.55 -> 7.657,
    # 10.407, 13.155 (half up)
    assert got["Profit"] == _m("7.66", "10.41", "13.16")
    assert got["Total hourly rate"] == _m("84.23", "114.48", "144.71")
    # the order on the sheet: wage, wage funds, fringes, taxes, insurance,
    # added lines, then the subtotal, overhead, profit and total
    assert [ln["label"] for ln in jm["lines"]] == [
        "Base wage",
        "Vacation",
        "Health",
        "Pension",
        "Annuity",
        "Training",
        "Industry",
        "Social Security",
        "Medicare",
        "Federal unemployment (FUTA)",
        "State unemployment (SUTA)",
        "Workers' compensation",
        "General liability insurance",
        "Small tools",
        "Safety",
        "Subtotal (cost)",
        "Overhead",
        "Profit",
        "Total hourly rate",
    ]
    # member-paid Dues is no cost; association-only Promotion is not
    # charged while the company is not a member
    assert "Dues" not in got and "Promotion" not in got


def test_every_column_adds_up_to_its_printed_total(client):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    rep = _sheet(client, b, setup["id"])
    for block in rep["blocks"]:
        lines = _lines(block)
        cost = [
            v
            for k, v in lines.items()
            if k not in ("Subtotal (cost)", "Overhead", "Profit", "Total hourly rate")
        ]
        for i in range(3):
            assert sum(c[i] for c in cost) == lines["Subtotal (cost)"][i]
            assert (
                lines["Subtotal (cost)"][i] + lines["Overhead"][i] + lines["Profit"][i]
                == lines["Total hourly rate"][i]
            )
            assert D(str(block["total"][i])).quantize(D("0.01")) == (
                lines["Total hourly rate"][i]
            )


def test_percent_of_and_dollars_over_rows_and_the_foreman_premium(client):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    blocks = _blocks(_sheet(client, b, setup["id"]))
    fm, ap = _lines(blocks["Foreman"]), _lines(blocks["Apprentice"])
    # Foreman: $5.00 over the journeyman's $40.00
    assert fm["Base wage"] == _m("45.00", "67.50", "90.00")
    # Annuity leaves the foreman premium out: 5% of the journeyman's 40 x m
    # plus vacation 3 = 5% of 43, 63, 83, as for the journeyman
    assert fm["Annuity"] == _m("2.15", "3.15", "4.15")
    # Training counts the premium: 1% of 45
    assert fm["Training"] == _m("0.45", "0.45", "0.45")
    # no Industry cell for the foreman: no line
    assert "Industry" not in fm
    # Apprentice: 50% of $40.00
    assert ap["Base wage"] == _m("20.00", "30.00", "40.00")
    # its own workers' compensation, 5% of the straight-time 20 + 3 = 23
    assert ap["Workers' compensation (class 1000)"] == _m("1.15", "1.15", "1.15")
    # Annuity 5% of 23, 33, 43
    assert ap["Annuity"] == _m("1.15", "1.65", "2.15")


def test_the_overtime_premium_counted_for_workers_comp_and_unscaled_lines(client):
    b = book(client)
    body = setup_body(
        b,
        wc_overrides=[],
        wc_include_overtime_premium=True,
        gl_base="wages",
        extra_lines=[
            {"name": "Bond", "kind": "per_hour", "amount": "0.5", "scales": True},
            {"name": "Safety", "kind": "percent", "amount": "2", "base": "base_wage"},
            {
                "name": "Equipment",
                "kind": "percent",
                "amount": "10",
                "base": "wages_fringes",
                "scales": True,
            },
        ],
        profit_base="subtotal",
    )
    setup = _post(client, f"{BASE}/setups", body)
    rep = _sheet(client, b, setup["id"], class_ids=[b["classes"]["Journeyman"]])
    assert [x["classification"] for x in rep["blocks"]] == ["Journeyman"]
    got = _lines(rep["blocks"][0])
    # workers' compensation 10% of the column's taxable wage 43, 63, 83
    assert got["Workers' compensation"] == _m("4.30", "6.30", "8.30")
    # liability 2% of wages alone: 0.86, 1.26, 1.66
    assert got["General liability insurance"] == _m("0.86", "1.26", "1.66")
    # Bond $0.50 scaled: 0.50, 0.75, 1.00
    assert got["Bond"] == _m("0.50", "0.75", "1.00")
    # Safety 2% of the straight-time base wage (40), not scaled
    assert got["Safety"] == _m("0.80", "0.80", "0.80")
    # Equipment 10% of wages and fringes, scaled: 58.05, 80.30, 102.55
    assert got["Equipment"] == _m("5.81", "8.03", "10.26")
    # profit on the subtotal alone
    for i in range(3):
        assert got["Profit"][i] == (got["Subtotal (cost)"][i] * D("0.1")).quantize(
            D("0.01")
        )


def test_a_monthly_fund_is_a_note_and_an_association_fund_when_a_member(client):
    b = book(client, association=True)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    rep = _sheet(client, b, setup["id"])
    for block in rep["blocks"]:
        assert "Assessment" not in _lines(block)
        # Promotion, association members only, now charged: $0.10 an hour
        assert _lines(block)["Promotion"] == _m("0.10", "0.10", "0.10")
    assert [n["text"] for n in rep["monthly_notes"]] == [
        "Assessment: $25.00 a month for each member (Journeyman, Foreman, "
        "Apprentice), billed by the month, not in the hourly rates above."
    ]


def test_a_local_with_wages_and_no_funds_still_gives_a_sheet(client):
    _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    lid = _post(client, "/api/union/locals", {"name": "Test Shop Rates"})["id"]
    cid = _post(
        client,
        f"/api/union/locals/{lid}/classifications",
        {"name": "Installer"},
    )["id"]
    sheet = _post(
        client,
        f"/api/union/locals/{lid}/sheets",
        {"label": "Shop 2026", "effective_from": "2026-01-01"},
    )
    _ok(
        client.put(
            f"/api/union/sheets/{sheet['id']}/grid",
            json={
                "wages": [
                    {"classification_id": cid, "method": "amount", "value": "30"}
                ],
                "cells": [],
            },
        )
    )
    setup = _post(
        client,
        f"{BASE}/setups",
        {
            "name": "Shop",
            "ss_percent": "6.2",
            "medicare_percent": "1.45",
            "futa_percent": "0",
            "suta_percent": "0",
            "gl_percent": "1",
            "overhead_percent": "15",
            "profit_percent": "10",
        },
    )
    # the local's sheet in force today, found from local_id alone
    rep = _ok(client.get(BASE, params={"local_id": lid, "setup_id": setup["id"]}))
    got = _lines(rep["blocks"][0])
    # 30, 45, 60; Social Security 6.2% = 1.86, 2.79, 3.72; Medicare 1.45% =
    # 0.435, 0.6525, 0.87; liability 1% = 0.30, 0.45, 0.60; FUTA and SUTA
    # at zero leave no line
    assert list(got) == [
        "Base wage",
        "Social Security",
        "Medicare",
        "General liability insurance",
        "Subtotal (cost)",
        "Overhead",
        "Profit",
        "Total hourly rate",
    ]
    assert got["Medicare"] == _m("0.44", "0.65", "0.87")
    # subtotal 32.60, 48.89, 65.19; overhead 15% = 4.89, 7.3335, 9.7785;
    # profit 10% of the subtotal = 3.26, 4.889, 6.519
    assert got["Subtotal (cost)"] == _m("32.60", "48.89", "65.19")
    assert got["Overhead"] == _m("4.89", "7.33", "9.78")
    assert got["Profit"] == _m("3.26", "4.89", "6.52")
    assert got["Total hourly rate"] == _m("40.75", "61.11", "81.49")
    assert rep["monthly_notes"] == []


def test_with_no_setup_saved_the_starting_figures_are_used(client):
    b = book(client)
    start = _ok(client.get(f"{BASE}/starting-figures"))
    assert start["ss_percent"] == 6.2 and start["medicare_percent"] == 1.45
    assert start["futa_percent"] == 0.6 and start["futa_wage_base"] == 7000
    assert any("wage base" in n for n in start["notes"])
    rep = _sheet(client, b)
    assert rep["setup_id"] is None
    got = _lines(_blocks(rep)["Journeyman"])
    assert got["Social Security"] == _m("2.67", "3.91", "5.15")
    assert "Overhead" not in got and "Profit" not in got
    # a new setup with the taxes left out starts from those figures
    s = _post(client, f"{BASE}/setups", {"name": "Plain"})
    assert s["ss_percent"] == 6.2 and s["suta_percent"] == start["suta_percent"]
    assert s["wc_percent"] == 0 and s["is_default"] is True


# ── choosing what goes on it ────────────────────────────────────────────


def test_the_classifications_chosen_and_the_refusals(client):
    b = book(client)
    jm, ap = b["classes"]["Journeyman"], b["classes"]["Apprentice"]
    rep = _sheet(client, b, class_ids=[ap, jm])
    # the sheet's order, whatever order they were asked in
    assert [x["classification"] for x in rep["blocks"]] == ["Journeyman", "Apprentice"]
    # an inactive classification is left off by default
    _ok(client.put(f"/api/union/classifications/{ap}", json={"is_active": False}))
    rep = _sheet(client, b)
    assert [x["classification"] for x in rep["blocks"]] == ["Journeyman", "Foreman"]
    other = _post(client, "/api/union/locals", {"name": "Test Local 31"})
    stranger = _post(
        client,
        f"/api/union/locals/{other['id']}/classifications",
        {"name": "Helper"},
    )["id"]
    r = client.get(BASE, params={"sheet_id": b["sheet"], "class_ids": [stranger]})
    assert r.status_code == 422 and "is not one of Test Local 30" in r.text
    r = client.get(BASE, params={"local_id": other["id"]})
    assert r.status_code == 422 and "no rate sheet in force today" in r.text
    r = client.get(BASE, params={"local_id": other["id"], "sheet_id": b["sheet"]})
    assert r.status_code == 422
    assert client.get(BASE, params={"sheet_id": 99999}).status_code == 404


def test_the_heading_words(client):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    rep = _sheet(client, b, setup["id"])
    assert rep["local_words"] == "Example Trades Union Local 30"
    assert rep["trade_words"] == "Example Trade"
    assert rep["prepared_for"] == "Example General Contractor"
    assert rep["dates_words"] == "from 06/01/2026, with no end"
    assert [c["title"] for c in rep["columns"]] == [
        "Straight time",
        "Time and a half",
        "Double time",
    ]
    rep = _sheet(
        client,
        b,
        setup["id"],
        local_words="Example Union, Local 30",
        trade_words="Example Trade, inside",
        prepared_for="Another Example Builder",
        project="Example Library Addition",
    )
    assert rep["local_words"] == "Example Union, Local 30"
    assert rep["trade_words"] == "Example Trade, inside"
    assert rep["prepared_for"] == "Another Example Builder"
    assert rep["project"] == "Example Library Addition"


# ── setups ──────────────────────────────────────────────────────────────


def test_setups_save_default_and_edit(client, db_session):
    b = book(client)
    a = _post(client, f"{BASE}/setups", setup_body(b))
    assert a["is_default"] is True  # the first is the default
    assert a["wc_overrides"] == [
        {
            "classification_id": b["classes"]["Apprentice"],
            "percent": 5.0,
            "code": "1000",
        }
    ]
    assert [x["name"] for x in a["extra_lines"]] == ["Small tools", "Safety"]
    second = _post(client, f"{BASE}/setups", setup_body(b, name="Test Contractor B"))
    assert second["is_default"] is False
    r = client.post(f"{BASE}/setups", json=setup_body(b))
    assert r.status_code == 409 and "already on file" in r.text
    # the default is used when none is named
    assert _sheet(client, b)["setup_name"] == "Test Contractor A"
    # edit: only what is sent changes; a list sent replaces the list
    got = _ok(
        client.put(
            f"{BASE}/setups/{second['id']}",
            json={"overhead_percent": "12.5", "extra_lines": [], "is_default": True},
        )
    )
    assert got["overhead_percent"] == 12.5 and got["extra_lines"] == []
    assert got["ss_percent"] == 6.2 and got["is_default"] is True
    listed = _ok(client.get(f"{BASE}/setups"))
    assert [(s["name"], s["is_default"]) for s in listed] == [
        ("Test Contractor B", True),
        ("Test Contractor A", False),
    ]
    assert _sheet(client, b)["setup_name"] == "Test Contractor B"
    # refusals
    r = client.put(f"{BASE}/setups/{a['id']}", json={"ss_percent": "101"})
    assert r.status_code == 422
    r = client.put(f"{BASE}/setups/{a['id']}", json={"gl_base": "payroll"})
    assert r.status_code == 422 and "liability insurance base" in r.text
    r = client.put(
        f"{BASE}/setups/{a['id']}",
        json={"wc_overrides": [{"classification_id": 99999, "percent": "1"}]},
    )
    assert r.status_code == 422 and "not on file" in r.text
    r = client.put(
        f"{BASE}/setups/{a['id']}",
        json={
            "extra_lines": [
                {"name": "X", "kind": "per_hour", "amount": "1", "base": "gross"}
            ]
        },
    )
    assert r.status_code == 422
    r = client.put(f"{BASE}/setups/{a['id']}", json={"name": "Test Contractor B"})
    assert r.status_code == 409
    # deleting the default makes the first left the default
    _ok(client.delete(f"{BASE}/setups/{second['id']}"))
    assert _ok(client.get(f"{BASE}/setups/{a['id']}"))["is_default"] is True
    assert client.get(f"{BASE}/setups/{second['id']}").status_code == 404


def test_the_setup_remembers_the_rate_sheet_it_was_printed_from(client, db_session):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    assert setup["last_sheet_id"] is None
    _sheet(client, b, setup["id"])  # showing it on screen is not printing
    assert _ok(client.get(f"{BASE}/setups/{setup['id']}"))["last_sheet_id"] is None
    r = client.get(
        f"{BASE}/csv", params={"sheet_id": b["sheet"], "setup_id": setup["id"]}
    )
    assert r.status_code == 200
    got = _ok(client.get(f"{BASE}/setups/{setup['id']}"))
    assert got["last_sheet_id"] == b["sheet"]
    assert got["last_sheet_label"] == "Test Sheet A"
    assert got["last_local_name"] == "Test Local 30"
    assert got["last_printed_at"]


# ── output ──────────────────────────────────────────────────────────────


def test_the_csv(client):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    r = client.get(
        f"{BASE}/csv",
        params={
            "sheet_id": b["sheet"],
            "setup_id": setup["id"],
            "prepared_for": "Example GC",
        },
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "Labor-Rate-Sheet_Test-Local-30_Example-GC_2026-06-01.csv" in (
        r.headers["content-disposition"]
    )
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert rows[0] == [
        "classification",
        "line",
        "kind",
        "basis",
        "straight_time",
        "time_and_a_half",
        "double_time",
    ]
    by = {(x[0], x[1]): x for x in rows[1:]}
    assert by[("Journeyman", "Pension")][2:] == [
        "fund",
        "$2.00/hr paid",
        "2.00",
        "3.00",
        "4.00",
    ]
    assert by[("Journeyman", "Total hourly rate")][4:] == ["84.23", "114.48", "144.71"]
    assert by[("Apprentice", "Assessment")][2:] == [
        "monthly_fund",
        "$25.00 a month for each member",
        "",
        "",
        "",
    ]
    assert ("Journeyman", "Dues") not in by


def test_the_document_renders(client, db_session):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    report_setup = db_session.get(UnionLaborRateSetup, setup["id"])
    from app.models.union_payroll import UnionRateSheet

    sheet = db_session.get(UnionRateSheet, b["sheet"])
    report = ulr.build(
        db_session, sheet, report_setup, project="Example Library Addition"
    )
    html = ulr.render_html(db_session, report)
    assert "LABOR RATE SHEET" in html
    assert "Example Trades Union Local 30" in html and "Example Trade" in html
    assert "Prepared for" in html and "Example General Contractor" in html
    assert "Project: Example Library Addition" in html
    assert "In force from 06/01/2026, with no end" in html
    assert "Signature" in html and "Name and title" in html
    assert html.count('class="footer"') == 1
    assert "$84.23" in html and "$144.71" in html
    assert "Assessment: $25.00 a month" in html
    assert "Dues" not in html
    # the print page and the PDF
    params = {"sheet_id": b["sheet"], "setup_id": setup["id"]}
    page = client.get(f"{BASE}/print", params=params)
    assert page.status_code == 200 and "LABOR RATE SHEET" in page.text
    assert "window.print" in page.text
    pdf = client.get(f"{BASE}/pdf", params=params)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


# ── who may reach it ────────────────────────────────────────────────────


def test_only_an_administrator_or_a_payroll_token_reaches_it(client, db_session):
    b = book(client)
    setup = _post(client, f"{BASE}/setups", setup_body(b))
    paths = [
        f"{BASE}/setups",
        f"{BASE}/setups/{setup['id']}",
        f"{BASE}/starting-figures",
        f"{BASE}?sheet_id={b['sheet']}",
        f"{BASE}/csv?sheet_id={b['sheet']}",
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
        r = client.post(f"{BASE}/setups", json={"name": "Not Allowed"})
        assert r.status_code == 403, role
    granted = TestClient(app)
    granted.headers["Authorization"] = f"Bearer {tok['token']}"
    for p in paths:
        assert granted.get(p).status_code == 200, p
    assert granted.post(f"{BASE}/setups", json={"name": "Via Token"}).status_code == 201
    refused = TestClient(app)
    refused.headers["Authorization"] = f"Bearer {plain['token']}"
    assert refused.get(f"{BASE}/setups").status_code == 403


def test_the_audit_log_keeps_the_setups_for_an_administrator():
    assert "union_labor_rate_setups" in HR_TABLES


# ── docs ────────────────────────────────────────────────────────────────


def test_the_docs_say_it():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = changelog[
        changelog.index("### Unreleased") : changelog.index("### v2.33.0")
    ]
    assert "\n\n*The labor rate sheet.* " in unreleased
    assert "general contractor" in unreleased
    feats = (ROOT / "docs/features.md").read_text(encoding="utf-8")
    assert "\n  - **The labor rate sheet** — " in feats
    assert "Wage determination and trade" in feats
    assert "| `/api/union/labor-rate` |" in feats
