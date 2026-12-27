"""Leases and the rent roll (app/services/leases.py).

A landlord keeps each property as a customer and each tenant as a
sub-customer under it (#638). A lease is the agreement with one tenant: the
unit and its square feet, the lease type, the term, the starting rent and
the rent steps after it, the recoveries billed each month and the deposit
held. The rent roll reads them as of a date, and a lease's monthly bill is
an ordinary recurring invoice that bills the rent in effect on each bill's
date.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.models.invoices import Invoice
from app.models.leases import Lease
from app.models.recurring import RecurringInvoice
from app.services import leases as svc
from app.services.recurring_service import generate_due_invoices

ON = {"company_type": "real_estate", "feature_property_management": "true"}


def _customer(client, name, **extra):
    r = client.post("/api/customers", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _item(client, name):
    r = client.post(
        "/api/items", json={"name": name, "item_type": "service", "rate": 0}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _lease(client, **body):
    r = client.post("/api/leases", json=body)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def building(client, seed_accounts):
    """Elm Street (the property) with three tenants under it, and the rent
    and recoveries items, in a real estate company with Property Management on."""
    r = client.put("/api/settings", json=ON)
    assert r.status_code == 200, r.text
    prop = _customer(client, "Elm Street")
    t = {
        name: _customer(client, name, parent_customer_id=prop["id"])
        for name in ("Acme Fence", "Bluejay Storage", "Corner Auto")
    }
    return {
        "property": prop,
        "tenants": t,
        "rent": _item(client, "Rent"),
        "cam": _item(client, "CAM recoveries"),
    }


def test_rent_on_follows_the_steps():
    le = Lease(start_date=date(2026, 1, 1), monthly_rent=Decimal("1000"))
    svc.set_steps(
        le,
        [
            type("S", (), {"effective_date": date(2027, 1, 1), "monthly_rent": 1030})(),
            type(
                "S", (), {"effective_date": date(2028, 1, 1), "monthly_rent": 1060.9}
            )(),
        ],
    )
    assert svc.rent_on(le, date(2026, 12, 31)) == Decimal("1000.00")
    assert svc.rent_on(le, date(2027, 1, 1)) == Decimal("1030.00")
    assert svc.rent_on(le, date(2029, 6, 1)) == Decimal("1060.90")
    assert svc.next_step_after(le, date(2027, 3, 1)).effective_date == date(2028, 1, 1)


@pytest.mark.parametrize(
    "start,end,move_out,on,status",
    [
        (date(2027, 1, 1), date(2028, 12, 31), None, date(2026, 12, 20), "upcoming"),
        (date(2026, 1, 1), date(2027, 12, 31), None, date(2026, 12, 20), "active"),
        (date(2026, 1, 1), None, None, date(2026, 12, 20), "month_to_month"),
        (date(2025, 1, 1), date(2025, 12, 31), None, date(2026, 12, 20), "holdover"),
        (date(2025, 1, 1), None, date(2026, 6, 30), date(2026, 12, 20), "ended"),
    ],
)
def test_status_on_a_date(start, end, move_out, on, status):
    le = Lease(start_date=start, end_date=end, move_out_date=move_out)
    assert svc.status_on(le, on) == status


def test_months_remaining_counts_through_the_end_date():
    le = Lease(start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
    assert svc.months_remaining(le, date(2026, 12, 1)) == Decimal("1.0")
    assert svc.months_remaining(le, date(2026, 1, 1)) == Decimal("12.0")
    assert svc.months_remaining(le, date(2026, 11, 16)) == Decimal("1.5")
    # no term to count: month to month
    assert (
        svc.months_remaining(Lease(start_date=date(2026, 1, 1)), date(2026, 5, 1))
        is None
    )


def test_a_lease_is_saved_and_read_back(client, building):
    acme = building["tenants"]["Acme Fence"]
    out = _lease(
        client,
        customer_id=acme["id"],
        unit="Bay 1",
        square_feet=10000,
        lease_type="nnn",
        start_date="2026-01-01",
        end_date="2028-12-31",
        monthly_rent="5000.00",
        monthly_recoveries="750.00",
        security_deposit="10000.00",
        rent_item_id=building["rent"]["id"],
        recoveries_item_id=building["cam"]["id"],
        steps=[
            {"effective_date": "2027-01-01", "monthly_rent": "5150.00"},
            {"effective_date": "2028-01-01", "monthly_rent": "5304.50"},
        ],
    )
    assert out["property_name"] == "Elm Street"
    assert out["tenant_name"] == "Acme Fence"
    assert out["lease_type_label"] == "Triple net (NNN)"
    assert len(out["steps"]) == 2
    got = client.get(f"/api/leases/{out['id']}", params={"as_of": "2027-06-01"}).json()
    assert got["current_rent"] == "5150.00"
    assert got["annual_rent"] == "61800.00"
    assert got["annual_rent_per_sf"] == "6.18"
    assert got["next_step_date"] == "2028-01-01"
    assert got["status"] == "active"


def test_the_refusals(client, building):
    acme = building["tenants"]["Acme Fence"]
    base = dict(customer_id=acme["id"], start_date="2026-01-01", monthly_rent="100.00")
    r = client.post("/api/leases", json={**base, "end_date": "2025-12-31"})
    assert r.status_code == 422 and "can't end before it starts" in r.text
    r = client.post(
        "/api/leases",
        json={**base, "steps": [{"effective_date": "2026-01-01", "monthly_rent": "1"}]},
    )
    assert r.status_code == 422 and "not after the lease start" in r.text
    r = client.post("/api/leases", json={**base, "lease_type": "net"})
    assert r.status_code == 422 and "Lease type must be" in r.text
    r = client.post("/api/leases", json={**base, "monthly_rent": "100.001"})
    assert r.status_code == 422
    r = client.post("/api/leases", json={**base, "customer_id": 99999})
    assert r.status_code == 404
    r = client.post("/api/leases", json={**base, "rent": "100.00"})
    assert r.status_code == 422  # an unknown field is refused, not dropped
    same = building["rent"]["id"]
    r = client.post(
        "/api/leases",
        json={**base, "rent_item_id": same, "recoveries_item_id": same},
    )
    assert r.status_code == 422 and "item of their own" in r.text


def test_the_rent_roll_groups_by_property_and_totals_the_tenants_in_place(
    client, building
):
    t = building["tenants"]
    _lease(
        client,
        customer_id=t["Acme Fence"]["id"],
        unit="Bay 1",
        square_feet=10000,
        start_date="2026-01-01",
        end_date="2027-12-31",
        monthly_rent="5000.00",
        security_deposit="5000.00",
    )
    _lease(  # month to month
        client,
        customer_id=t["Bluejay Storage"]["id"],
        unit="Bay 2",
        square_feet=5000,
        start_date="2024-06-01",
        monthly_rent="2500.00",
    )
    _lease(  # signed, starts next year: listed, not in place
        client,
        customer_id=t["Corner Auto"]["id"],
        unit="Bay 3",
        square_feet=2500,
        start_date="2027-02-01",
        end_date="2030-01-31",
        monthly_rent="1500.00",
    )
    # a tenant of another property, with no parent: its own property
    solo = _customer(client, "Riverside Tenant")
    _lease(
        client,
        customer_id=solo["id"],
        start_date="2025-01-01",
        end_date="2025-12-31",  # holdover
        monthly_rent="8000.00",
        square_feet=40000,
    )
    rr = client.get("/api/leases/rent-roll", params={"as_of": "2026-12-20"}).json()
    names = [p["property_name"] for p in rr["properties"]]
    assert names == ["Elm Street", "Riverside Tenant"]
    elm = rr["properties"][0]
    assert [r["unit"] for r in elm["leases"]] == ["Bay 1", "Bay 2", "Bay 3"]
    assert [r["status"] for r in elm["leases"]] == [
        "active",
        "month_to_month",
        "upcoming",
    ]
    rt = elm["totals"]
    assert rt["leases_in_place"] == 2 and rt["leases_upcoming"] == 1
    assert rt["square_feet"] == "15000.00"
    assert rt["current_rent"] == "7500.00"
    assert rt["annual_rent"] == "90000.00"
    assert rt["annual_rent_per_sf"] == "6.00"
    assert rt["security_deposit"] == "5000.00"
    assert rt["month_to_month"] == 1
    # only Bay 1 has a term: 12.4 months left of $60,000 a year
    assert rt["walt_years"] == "1.0"
    whole = rr["totals"]
    assert whole["leases_in_place"] == 3
    assert whole["current_rent"] == "15500.00"
    assert whole["month_to_month"] == 2  # Bluejay and the holdover
    assert whole["holding_over"] == 1

    # the leases ending within 400 days: Bay 1 only (Bay 3's term ends later)
    soon = client.get(
        "/api/leases/rent-roll",
        params={"as_of": "2026-12-20", "expiring_within_days": 400},
    ).json()
    units = [r["unit"] for p in soon["properties"] for r in p["leases"]]
    assert units == ["Bay 1"]

    # one property's
    only = client.get(
        "/api/leases/rent-roll",
        params={"as_of": "2026-12-20", "property_id": building["property"]["id"]},
    ).json()
    assert [p["property_name"] for p in only["properties"]] == ["Elm Street"]


def test_a_moved_out_tenant_leaves_the_rent_roll(client, building):
    acme = building["tenants"]["Acme Fence"]
    le = _lease(
        client,
        customer_id=acme["id"],
        start_date="2025-01-01",
        monthly_rent="1000.00",
    )
    r = client.put(f"/api/leases/{le['id']}", json={"move_out_date": "2026-11-30"})
    assert r.status_code == 200, r.text
    rr = client.get("/api/leases/rent-roll", params={"as_of": "2026-12-20"}).json()
    assert rr["properties"] == []
    rr = client.get(
        "/api/leases/rent-roll", params={"as_of": "2026-12-20", "include_ended": True}
    ).json()
    assert rr["properties"][0]["leases"][0]["status"] == "ended"
    assert rr["totals"]["leases_in_place"] == 0


def test_the_rent_roll_downloads_as_csv(client, building):
    _lease(
        client,
        customer_id=building["tenants"]["Acme Fence"]["id"],
        unit="=cmd",  # a formula is kept as text
        start_date="2026-01-01",
        monthly_rent="5000.00",
        square_feet=10000,
    )
    r = client.get(
        "/api/leases/rent-roll", params={"as_of": "2026-12-20", "format": "csv"}
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig")
    assert "Rent roll as of 2026-12-20" in text
    assert "Elm Street,'=cmd,Acme Fence" in text
    assert "Total in place" in text


def test_billing_bills_the_rent_in_effect_on_each_bills_date(
    client, building, db_session
):
    acme = building["tenants"]["Acme Fence"]
    le = _lease(
        client,
        customer_id=acme["id"],
        unit="Bay 1",
        start_date="2026-11-01",
        end_date="2027-10-31",
        monthly_rent="1000.00",
        monthly_recoveries="200.00",
        rent_item_id=building["rent"]["id"],
        recoveries_item_id=building["cam"]["id"],
        steps=[{"effective_date": "2027-01-01", "monthly_rent": "1100.00"}],
    )
    r = client.post(f"/api/leases/{le['id']}/billing", json={"first_due": "2026-12-01"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["billing_active"] and out["billing_next_due"] == "2026-12-01"
    rec = db_session.get(RecurringInvoice, out["recurring_invoice_id"])
    assert rec.end_date is None  # the term does not end it, a move-out does
    assert [(ln.description, Decimal(str(ln.rate))) for ln in rec.lines] == [
        ("Rent — Bay 1", Decimal("1000.0000")),
        ("Recoveries (CAM, taxes, insurance)", Decimal("200.0000")),
    ]

    # December bills the starting rent, January the step
    first = generate_due_invoices(db_session, as_of=date(2026, 12, 1))
    second = generate_due_invoices(db_session, as_of=date(2027, 1, 1))
    assert len(first) == 1 and len(second) == 1
    dec = db_session.get(Invoice, first[0])
    jan = db_session.get(Invoice, second[0])
    assert dec.total == Decimal("1200.00")
    assert jan.total == Decimal("1300.00")
    assert dec.tax_amount == 0 and jan.tax_amount == 0

    # the tenant owes both on the rent roll
    rr = client.get("/api/leases/rent-roll", params={"as_of": "2027-01-15"}).json()
    assert rr["properties"][0]["leases"][0]["balance"] == "2500.00"


def test_a_billed_lease_keeps_its_schedule_in_step(client, building, db_session):
    acme = building["tenants"]["Acme Fence"]
    le = _lease(
        client,
        customer_id=acme["id"],
        start_date="2026-01-01",
        end_date="2027-12-31",
        monthly_rent="1000.00",
        rent_item_id=building["rent"]["id"],
        recoveries_item_id=building["cam"]["id"],
    )
    out = client.post(f"/api/leases/{le['id']}/billing", json={}).json()
    rec_id = out["recurring_invoice_id"]
    # recoveries added later: the schedule gets the line
    client.put(f"/api/leases/{le['id']}", json={"monthly_recoveries": "300.00"})
    rec = db_session.get(RecurringInvoice, rec_id)
    db_session.refresh(rec)
    assert len(rec.lines) == 2
    # the tenant moves out: the bill stops at the move-out
    client.put(f"/api/leases/{le['id']}", json={"move_out_date": "2027-03-31"})
    db_session.refresh(rec)
    assert rec.end_date == date(2027, 3, 31)
    # a lease whose bill still runs is not deleted
    r = client.delete(f"/api/leases/{le['id']}")
    assert r.status_code == 409 and "move-out date" in r.text


def test_billing_needs_the_items(client, building):
    acme = building["tenants"]["Acme Fence"]
    le = _lease(
        client,
        customer_id=acme["id"],
        start_date="2026-01-01",
        monthly_rent="1000.00",
        monthly_recoveries="100.00",
    )
    r = client.post(f"/api/leases/{le['id']}/billing", json={})
    assert r.status_code == 422 and "rent item" in r.text
    client.put(f"/api/leases/{le['id']}", json={"rent_item_id": building["rent"]["id"]})
    r = client.post(f"/api/leases/{le['id']}/billing", json={})
    assert r.status_code == 422 and "recoveries item" in r.text


def test_a_schedule_with_no_lease_runs_as_before(
    db_session, seed_accounts, seed_customer
):
    from app.models.recurring import RecurringInvoiceLine

    rec = RecurringInvoice(
        customer_id=seed_customer.id,
        frequency="monthly",
        start_date=date(2026, 1, 1),
        next_due=date(2026, 1, 1),
        is_active=True,
        terms="Net 30",
        tax_rate=0,
    )
    db_session.add(rec)
    db_session.flush()
    db_session.add(
        RecurringInvoiceLine(
            recurring_invoice_id=rec.id, quantity=1, rate=250, description="Retainer"
        )
    )
    db_session.commit()
    assert svc.lease_for_schedule(db_session, rec) is None
    ids = generate_due_invoices(db_session, as_of=date(2026, 1, 1))
    assert db_session.get(Invoice, ids[0]).total == Decimal("250.00")


def test_the_lease_filters(client, building):
    t = building["tenants"]
    _lease(
        client,
        customer_id=t["Acme Fence"]["id"],
        start_date="2026-01-01",
        monthly_rent="1",
    )
    _lease(
        client,
        customer_id=t["Bluejay Storage"]["id"],
        start_date="2027-01-01",
        monthly_rent="1",
    )
    r = client.get("/api/leases", params={"as_of": "2026-12-20", "status": "upcoming"})
    assert [x["tenant_name"] for x in r.json()] == ["Bluejay Storage"]
    r = client.get("/api/leases", params={"status": "soon"})
    assert r.status_code == 422
    r = client.get("/api/leases", params={"asof": "2026-12-20"})
    assert r.status_code == 422  # a misspelled filter is refused


def test_the_pages_are_wired_into_the_window():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app/static/js/app.js").read_text(encoding="utf-8")
    index = (root / "index.html").read_text(encoding="utf-8")
    assert "'/leases':" in app_js and "'/rent-roll':" in app_js
    assert '<script src="/static/js/leases.js"></script>' in index
    assert 'data-page="leases"' in index
    # a read-only sign-in is not offered billing or delete
    assert "'LeasesPage.setUpBilling', 'LeasesPage.remove'" in app_js
    # a real estate company's pages, under their own switch
    assert app_js.count("realEstate: true, render: () => LeasesPage.render()") == 1
    assert app_js.count("realEstate: true, render: () => RentRollPage.render()") == 1
    assert "pages: ['leases', 'rent-roll'], rack: ['new_lease']" in app_js


def test_only_a_real_estate_company_with_the_area_on_has_leases(client, building):
    """Property Management (#1631), beside Brokerage and apart from it."""
    _lease(
        client,
        customer_id=building["tenants"]["Acme Fence"]["id"],
        start_date="2026-01-01",
        monthly_rent="1000.00",
    )

    def refused(words):
        for path in ("/api/leases", "/api/leases/rent-roll", "/api/leases/1"):
            r = client.get(path)
            assert r.status_code == 409, (path, r.text)
            assert words in r.json()["detail"]
        assert client.post("/api/leases", json={}).status_code == 409

    # every other company type is refused, whatever is stored, reads included
    for other in ("business", "nonprofit", "construction"):
        r = client.put("/api/settings", json={"company_type": other})
        assert r.status_code == 200, r.text
        refused("for real estate companies")
        keys = {
            f["key"] for f in client.get("/api/settings/features").json()["features"]
        }
        assert "property_management" not in keys
    # and a real estate company until it is turned on; Brokerage is apart
    r = client.put(
        "/api/settings",
        json={
            **ON,
            "feature_property_management": "false",
            "feature_brokerage": "true",
        },
    )
    assert r.status_code == 200, r.text
    refused("turned off for this company")
    r = client.put("/api/settings", json=ON)
    assert len(client.get("/api/leases").json()) == 1
    r = client.put("/api/settings", json={"feature_property_management": "false"})
    assert r.json()["feature_notes"] == [
        "1 lease stays as entered and shows again when Property Management is "
        "turned back on."
    ]


def test_there_is_no_company_type_of_its_own(client, db_session):
    """The type the work first came with is not offered; a setting that holds
    the word reads as real estate, so its leases are where they belong."""
    from app.models.settings import Settings
    from app.services.company_type import COMPANY_TYPES
    from app.services.terminology import terms_from_db

    assert "property_management" not in COMPANY_TYPES
    r = client.put("/api/settings", json={"company_type": "property_management"})
    assert r.status_code == 422, r.text
    r = client.put("/api/settings", json=ON)
    row = db_session.query(Settings).filter(Settings.key == "company_type").one()
    row.value = "property_management"
    db_session.commit()
    assert client.get("/api/settings").json()["company_type"] == "real_estate"
    assert terms_from_db(db_session).is_real_estate
    assert client.get("/api/leases").status_code == 200


def test_the_note_names_the_bills_that_keep_running(client, building):
    le = _lease(
        client,
        customer_id=building["tenants"]["Acme Fence"]["id"],
        start_date="2026-01-01",
        monthly_rent="1000.00",
        rent_item_id=building["rent"]["id"],
    )
    r = client.post(f"/api/leases/{le['id']}/billing", json={})
    assert r.status_code == 200, r.text
    feats = client.get("/api/settings/features").json()["features"]
    note = {f["key"]: f["note"] for f in feats}["property_management"]
    assert "1 monthly bill still runs" in note and "Recurring Invoices" in note


def test_the_migration_adds_and_drops_the_two_tables(tmp_path):
    import sqlite3
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parents[1]
    db = tmp_path / "leases.db"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1  # one chain; test_migration_chain_770 walks it
    assert script.get_revision("b7e2a4c61d90").down_revision == "f31a1f780ca0"
    command.upgrade(cfg, "f31a1f780ca0")

    def tables():
        with sqlite3.connect(db) as conn:
            return {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }

    assert not {"leases", "lease_rent_steps"} & tables()
    command.upgrade(cfg, "b7e2a4c61d90")  # its own step (#770)
    assert {"leases", "lease_rent_steps"} <= tables()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO customers (id, name, is_active) VALUES (1, 'A', 1)")
        conn.execute(
            "INSERT INTO leases (id, customer_id, start_date) VALUES (1, 1, '2026-01-01')"
        )
        row = conn.execute(
            "SELECT lease_type, monthly_rent, monthly_recoveries, security_deposit"
            " FROM leases"
        ).fetchone()
        assert row[0] == "gross" and [float(x) for x in row[1:]] == [0, 0, 0]
        conn.execute(
            "INSERT INTO lease_rent_steps (lease_id, effective_date, monthly_rent)"
            " VALUES (1, '2027-01-01', 10)"
        )
        # one step a date
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO lease_rent_steps (lease_id, effective_date, monthly_rent)"
                " VALUES (1, '2027-01-01', 20)"
            )
    command.upgrade(cfg, "b7e2a4c61d90")  # again: a no-op
    command.downgrade(cfg, "f31a1f780ca0")
    assert not {"leases", "lease_rent_steps"} & tables()
