"""Nonprofit corporation as the Legal entity (#1705): what it files, what
choosing it at setup and in Settings does, and what reads it."""

import secrets
from datetime import date

from app.models.transactions import Transaction
from app.routes.reports import pack_pages
from app.seed.chart_of_accounts import equity_family
from app.services.entity_equity import apply_entity_equity
from app.services.settings_service import entity_info


def test_what_a_nonprofit_corporation_files():
    info = entity_info({"entity_type": "nonprofit_corp"})
    assert info == {
        "entity_type": "nonprofit_corp",
        "election": "",
        "label": "a nonprofit corporation",
        "return_form": "Form 990",
        "schedule_c": False,
        "nonprofit": False,
    }
    # no owners: no draw, partner or shareholder accounts of its own
    assert equity_family(info["return_form"]) == ""


def test_setup_as_a_nonprofit_corporation_makes_a_nonprofit(
    unauthed_client, db_session, seed_accounts
):
    r = unauthed_client.post(
        "/api/auth/setup",
        json={
            "password": secrets.token_urlsafe(16),
            "company_name": "Lantern Hill Arts",
            "entity_type": "nonprofit_corp",
        },
    )
    assert r.is_success, r.text
    s = unauthed_client.get("/api/settings").json()
    assert (s["entity_type"], s["company_type"]) == ("nonprofit_corp", "nonprofit")
    assert s["entity"]["return_form"] == "Form 990"
    names = {a["name"] for a in unauthed_client.get("/api/accounts").json()}
    assert "Net Assets With Donor Restrictions" in names


def test_setup_of_books_with_postings_keeps_their_type(
    unauthed_client, db_session, seed_accounts
):
    db_session.add(Transaction(date=date(2026, 3, 2), description="Opening"))
    db_session.commit()
    r = unauthed_client.post(
        "/api/auth/setup",
        json={
            "password": secrets.token_urlsafe(16),
            "entity_type": "nonprofit_corp",
        },
    )
    assert r.is_success, r.text
    s = unauthed_client.get("/api/settings").json()
    assert (s["entity_type"], s["company_type"]) == ("nonprofit_corp", "business")


def test_settings_changes_the_entity_type_alone(client, db_session, seed_accounts):
    r = client.put("/api/settings", json={"entity_type": "nonprofit_corp"})
    assert r.status_code == 200, r.text
    assert r.json()["company_type"] == "business"
    assert r.json()["entity_equity"]["applied"] is False
    assert r.json()["entity_equity"]["note"] == ""
    out = apply_entity_equity(db_session, entity_info(r.json()))
    assert out["family"] == "" and out["applied"] is False


def test_the_tax_reports_answer_for_a_nonprofit_corporation(client):
    client.put("/api/settings", json={"entity_type": "nonprofit_corp"})
    r = client.get("/api/tax/schedule-c")
    assert r.status_code == 409
    assert r.json()["detail"]["message"] == (
        "This company is a nonprofit corporation; it files Form 990, not "
        "Schedule C. Change the entity type under Settings → Company if that "
        "is wrong."
    )
    r = client.get("/api/tax/return")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "no_entity_return"
    r = client.get("/api/tax/worksheets")
    assert r.status_code == 200
    assert r.json()["draws"] is None


def test_the_statement_of_changes_in_equity_names_no_owner(client):
    r = client.put("/api/settings", json={"entity_type": "nonprofit_corp"})
    assert r.status_code == 200, r.text
    family = pack_pages._family(client.get("/api/settings").json())
    assert pack_pages._OWNER_WORDS[family] == (
        "Contributions",
        "Draws and distributions",
    )
