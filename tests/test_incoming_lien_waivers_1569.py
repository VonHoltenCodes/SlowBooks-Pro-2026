"""Lien waivers received, lien notices received, and payment holds from the
paperwork (#1569).

- A waiver a sub or supplier gave us is recorded with the vendor, the job,
  the bill (and the purchase order the bill was billed against), the kind,
  the through date, the amount and the day it came in; the signed paper is
  attached through the app's attachments. Listed by vendor, job and bill.
- A lien notice received on a job keeps the dates typed from it and works
  out none.
- For a Sub's open bill, three facts in the books say it should wait: an
  expired certificate of insurance, no W-9, and an earlier paid bill on the
  job with no unconditional waiver on file. With Settings ->
  program_payment_holds off (the default) they are only suggestions; on,
  SlowBooks Pro puts the bill on hold, saying it did and why. A person
  releases such a hold; an API token can't; the release sticks for the
  facts that stood, and placing and releasing are in the audit log.
"""

import secrets
from datetime import date, timedelta
from pathlib import Path


from app.models.audit import AuditLog
from app.models.bills import Bill
from app.models.contacts import Vendor
from app.models.users import User
from app.services import auth as auth_service
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
TODAY = date.today()


# ── helpers ──────────────────────────────────────────────────────────────


def _ok(r, code=(200, 201)):
    assert r.status_code in ((code,) if isinstance(code, int) else code), r.text
    return r.json()


def _sub(client, name="Ridgeline Framing", w9=True, coi=None):
    return _ok(
        client.post(
            "/api/vendors",
            json={
                "name": name,
                "vendor_type": "sub",
                "w9_on_file": w9,
                "coi_expires": (coi or TODAY + timedelta(days=200)).isoformat(),
            },
        )
    )


def _job(client, customer_id, name="Harbor Street addition"):
    return _ok(
        client.post("/api/jobs", json={"customer_id": customer_id, "name": name})
    )


def _bill(client, seed_accounts, vendor_id, job_id=None, number=None, amount=1000):
    body = {
        "vendor_id": vendor_id,
        "date": (TODAY - timedelta(days=20)).isoformat(),
        "terms": "Net 30",
        "lines": [
            {
                "account_id": seed_accounts["6900"].id,
                "description": "Framing draw",
                "amount": amount,
                "line_order": 0,
            }
        ],
    }
    if job_id:
        body["job_id"] = job_id
    if number:
        body["bill_number"] = number
    return client.post("/api/bills", json=body)


def _pay(client, seed_accounts, vendor_id, bill_id, amount=1000, headers=None):
    return client.post(
        "/api/bill-payments",
        json={
            "vendor_id": vendor_id,
            "date": (TODAY - timedelta(days=5)).isoformat(),
            "amount": amount,
            "method": "check",
            "pay_from_account_id": seed_accounts["1000"].id,
            "allocations": [{"bill_id": bill_id, "amount": amount}],
        },
        headers=headers,
    )


def _waiver(client, vendor_id, **extra):
    body = {
        "vendor_id": vendor_id,
        "waiver_type": "unconditional_progress",
        "amount": "1000.00",
    }
    body.update(extra)
    return client.post("/api/incoming-lien-waivers", json=body)


def _holds_on(client, on=True):
    _ok(
        client.put(
            "/api/settings",
            json={"program_payment_holds": "true" if on else "false"},
        )
    )


def _paid_draw(client, seed_accounts, customer_id):
    """A Sub with a paid first draw on a job (no waiver yet) and a second,
    open bill on the same job."""
    v = _sub(client)
    job = _job(client, customer_id)
    first = _ok(_bill(client, seed_accounts, v["id"], job["id"], "D-1"))
    _ok(_pay(client, seed_accounts, v["id"], first["id"]))
    second = _ok(_bill(client, seed_accounts, v["id"], job["id"], "D-2"))
    return v, job, first, second


# ── waivers received ─────────────────────────────────────────────────────


def test_a_waiver_takes_its_job_and_purchase_order_from_the_bill(
    client, seed_accounts, seed_customer
):
    v = _sub(client)
    job = _job(client, seed_customer.id)
    bill = _ok(_bill(client, seed_accounts, v["id"], job["id"], "R-7"))
    w = _ok(
        _waiver(
            client,
            v["id"],
            bill_id=bill["id"],
            through_date="2026-10-31",
            received_date="2026-11-04",
            signed_by=" Dana Whitfield ",
        ),
        201,
    )
    assert w["job_id"] == job["id"] and w["job_name"] == job["name"]
    assert w["bill_number"] == "R-7" and w["vendor_name"] == v["name"]
    assert w["amount"] == "1000.00" and w["through_date"] == "2026-10-31"
    assert w["received_date"] == "2026-11-04" and w["signed_by"] == "Dana Whitfield"
    # no received date: today, read here and not at import, since a run of
    # the suite can cross midnight
    before = date.today().isoformat()
    w2 = _ok(_waiver(client, v["id"], waiver_type="conditional_final"), 201)
    assert w2["received_date"] in (before, date.today().isoformat())
    # each way in lists it
    for q in (f"vendor_id={v['id']}", f"job_id={job['id']}", f"bill_id={bill['id']}"):
        ids = [x["id"] for x in _ok(client.get(f"/api/incoming-lien-waivers?{q}"))]
        assert w["id"] in ids
    assert [
        x["id"]
        for x in _ok(client.get(f"/api/incoming-lien-waivers?bill_id={bill['id']}"))
    ] == [w["id"]]


def test_a_waiver_must_agree_with_its_vendor_bill_and_job(
    client, seed_accounts, seed_customer
):
    v = _sub(client)
    other = _sub(client, "Copperline Electric")
    job = _job(client, seed_customer.id)
    job2 = _job(client, seed_customer.id, "Mill Pond kitchen")
    bill = _ok(_bill(client, seed_accounts, v["id"], job["id"]))
    r = _waiver(client, other["id"], bill_id=bill["id"])
    assert r.status_code == 400 and "is not Copperline Electric's" in r.json()["detail"]
    r = _waiver(client, v["id"], bill_id=bill["id"], job_id=job2["id"])
    assert r.status_code == 400 and "another job" in r.json()["detail"]
    r = _waiver(client, v["id"], waiver_type="partial")
    assert r.status_code == 422
    r = _waiver(client, v["id"], amount="-5")
    assert r.status_code == 422
    r = _waiver(client, v["id"], amount="10.005")
    assert r.status_code == 422
    assert (
        client.post(
            "/api/incoming-lien-waivers",
            json={"vendor_id": 999999, "waiver_type": "conditional_final", "amount": 1},
        ).status_code
        == 404
    )


def test_the_signed_paper_is_attached_and_goes_with_the_waiver(client, seed_accounts):
    v = _sub(client)
    w = _ok(_waiver(client, v["id"]), 201)
    up = client.post(
        f"/api/attachments/incoming_lien_waiver/{w['id']}",
        files={"file": ("signed waiver.pdf", b"%PDF-1.4 signed", "application/pdf")},
    )
    assert up.status_code == 201, up.text
    # only through the validated path: a type a browser would run is refused
    bad = client.post(
        f"/api/attachments/incoming_lien_waiver/{w['id']}",
        files={"file": ("x.html", b"<script></script>", "text/html")},
    )
    assert bad.status_code == 400
    assert (
        client.post(
            "/api/attachments/incoming_lien_waiver/999999",
            files={"file": ("a.pdf", b"%PDF", "application/pdf")},
        ).status_code
        == 404
    )
    got = _ok(client.get(f"/api/incoming-lien-waivers/{w['id']}"))
    assert got["attachment_count"] == 1
    files = _ok(client.get(f"/api/attachments/incoming_lien_waiver/{w['id']}"))
    assert [f["filename"] for f in files] == ["signed waiver.pdf"]
    assert _ok(client.delete(f"/api/incoming-lien-waivers/{w['id']}"))
    assert client.get(f"/api/incoming-lien-waivers/{w['id']}").status_code == 404
    assert client.get(f"/api/attachments/download/{files[0]['id']}").status_code == 404


def test_a_waiver_is_edited_in_place(client, seed_accounts, seed_customer):
    v = _sub(client)
    job = _job(client, seed_customer.id)
    w = _ok(_waiver(client, v["id"], job_id=job["id"]), 201)
    w2 = _ok(
        client.put(
            f"/api/incoming-lien-waivers/{w['id']}",
            json={"waiver_type": "unconditional_final", "amount": "250.50"},
        )
    )
    assert w2["waiver_type"] == "unconditional_final" and w2["amount"] == "250.50"
    assert w2["job_id"] == job["id"]
    r = client.put(
        f"/api/incoming-lien-waivers/{w['id']}", json={"received_date": None}
    )
    assert r.status_code == 422


# ── lien notices received ────────────────────────────────────────────────


def test_a_notice_keeps_the_dates_typed_and_works_out_none(client, seed_customer):
    job = _job(client, seed_customer.id)
    r = client.post(
        "/api/lien-notices",
        json={"job_id": job["id"], "notice_kind": "preliminary"},
    )
    assert r.status_code == 422 and "who sent the notice" in r.json()["detail"]
    n = _ok(
        client.post(
            "/api/lien-notices",
            json={
                "job_id": job["id"],
                "sender_name": "Gravel & Stone Supply",
                "notice_kind": "preliminary",
                "notice_date": "2026-09-02",
                "received_date": "2026-09-08",
                "amount": "4210.00",
            },
        ),
        201,
    )
    assert n["notice_date"] == "2026-09-02" and n["received_date"] == "2026-09-08"
    # no date the program worked out: no deadline, due or last day anywhere
    assert not {k for k in n if any(w in k for w in ("deadline", "due", "last_day"))}
    n2 = _ok(
        client.put(
            f"/api/lien-notices/{n['id']}", json={"notice_kind": "intent_to_lien"}
        )
    )
    assert n2["notice_kind"] == "intent_to_lien"
    listed = _ok(client.get(f"/api/lien-notices?job_id={job['id']}"))
    assert [x["id"] for x in listed] == [n["id"]]
    up = client.post(
        f"/api/attachments/lien_notice/{n['id']}",
        files={"file": ("notice.jpg", b"\xff\xd8\xff", "image/jpeg")},
    )
    assert up.status_code == 201, up.text
    assert _ok(client.get(f"/api/lien-notices/{n['id']}"))["attachment_count"] == 1
    assert _ok(client.delete(f"/api/lien-notices/{n['id']}"))
    assert _ok(client.get(f"/api/lien-notices?job_id={job['id']}")) == []


# ── the facts, as suggestions (the setting off) ──────────────────────────


def test_off_by_default_the_facts_are_suggestions_and_nothing_is_held(
    client, seed_accounts, seed_customer
):
    assert _ok(client.get("/api/settings"))["program_payment_holds"] == "false"
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    got = _ok(client.get(f"/api/bills/{second['id']}"))
    assert got["on_hold"] is False and got["hold_placed_by"] is None
    assert [s["kind"] for s in got["hold_suggestions"]] == ["waiver_missing"]
    assert "bill D-1 was paid on" in got["hold_suggestions"][0]["text"]
    listed = {b["id"]: b for b in _ok(client.get("/api/bills?open_only=true"))}
    assert listed[second["id"]]["hold_suggestions"] == got["hold_suggestions"]
    # the apply route writes nothing while the setting is off
    assert _ok(client.post("/api/bills/apply-program-holds"))["placed"] == 0
    # and the bill pays as before
    _ok(_pay(client, seed_accounts, v["id"], second["id"]), 201)


def test_each_fact_is_suggested_for_a_sub_only(client, seed_accounts):
    past = TODAY - timedelta(days=3)
    sub = _sub(client, "Lakeview Masonry", w9=False, coi=past)
    bill = _ok(_bill(client, seed_accounts, sub["id"]))
    kinds = [s["kind"] for s in bill["hold_suggestions"]]
    assert kinds == ["coi_expired", "no_w9"]
    assert past.isoformat() in bill["hold_suggestions"][0]["text"]
    # a vendor that is not a Sub never gets one
    plain = _ok(client.post("/api/vendors", json={"name": "City Water"}))
    other = _ok(_bill(client, seed_accounts, plain["id"]))
    assert other["hold_suggestions"] == []


def test_an_unconditional_waiver_settles_the_paid_draw_and_a_conditional_does_not(
    client, seed_accounts, seed_customer
):
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(
        _waiver(
            client, v["id"], bill_id=first["id"], waiver_type="conditional_progress"
        ),
        201,
    )
    assert _ok(client.get(f"/api/bills/{second['id']}"))["hold_suggestions"]
    w = _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["hold_suggestions"] == []
    # a waiver naming no bill covers the job's bills dated through its date
    _ok(client.delete(f"/api/incoming-lien-waivers/{w['id']}"))
    early = (TODAY - timedelta(days=30)).isoformat()
    _ok(_waiver(client, v["id"], job_id=job["id"], through_date=early), 201)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["hold_suggestions"]
    _ok(_waiver(client, v["id"], job_id=job["id"], through_date=TODAY.isoformat()), 201)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["hold_suggestions"] == []


def test_the_old_lien_waiver_status_still_counts(client, seed_accounts, seed_customer):
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(
        client.put(
            f"/api/bills/{first['id']}", json={"lien_waiver_status": "unconditional"}
        )
    )
    assert _ok(client.get(f"/api/bills/{second['id']}"))["hold_suggestions"] == []


def test_another_jobs_paid_draw_does_not_hold_this_one(
    client, seed_accounts, seed_customer
):
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    job2 = _job(client, seed_customer.id, "Quarry Road garage")
    third = _ok(_bill(client, seed_accounts, v["id"], job2["id"], "Q-1"))
    assert third["hold_suggestions"] == []


# ── the holds, placed by SlowBooks Pro (the setting on) ──────────────────


def test_on_the_program_places_the_hold_and_says_so(
    client, seed_accounts, seed_customer
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    assert second["on_hold"] is True and second["hold_placed_by"] == "program"
    assert second["hold_reason"].startswith(
        "Placed by SlowBooks Pro: Bill D-1 was paid on"
    )
    assert second["hold_reason"].endswith("is on file.")
    assert second["hold_suggestions"] == []
    r = _pay(client, seed_accounts, v["id"], second["id"])
    assert r.status_code == 409
    # the refusal says who placed it in its own words (NEW-307)
    assert r.json()["detail"].startswith("SlowBooks Pro put bill D-2 on payment hold")


def test_a_payment_holds_the_subs_other_open_bills_on_the_job(
    client, seed_accounts, seed_customer
):
    _holds_on(client)
    v = _sub(client)
    job = _job(client, seed_customer.id)
    a = _ok(_bill(client, seed_accounts, v["id"], job["id"], "A-1"))
    b = _ok(_bill(client, seed_accounts, v["id"], job["id"], "A-2"))
    assert a["on_hold"] is False and b["on_hold"] is False
    _ok(_pay(client, seed_accounts, v["id"], a["id"]), 201)
    got = _ok(client.get(f"/api/bills/{b['id']}"))
    assert got["on_hold"] is True and got["hold_placed_by"] == "program"


def test_turning_it_on_holds_the_open_bills_already_there(
    client, seed_accounts, seed_customer
):
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    r = _ok(client.put("/api/settings", json={"program_payment_holds": "true"}))
    assert r["program_holds_placed"] == 1
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is True


def test_a_certificate_that_expires_by_the_date_alone_is_held_at_payment(
    client, seed_accounts, db_session
):
    _holds_on(client)
    v = _sub(client)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is False
    # the date passes with nothing written: the vendor's date is now past
    row = db_session.get(Vendor, v["id"])
    row.coi_expires = TODAY - timedelta(days=1)
    db_session.commit()
    r = _pay(client, seed_accounts, v["id"], bill["id"])
    assert r.status_code == 409, r.text
    assert "certificate of insurance expired" in r.json()["detail"]
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is True and got["hold_placed_by"] == "program"
    assert float(got["amount_paid"]) == 0
    assert _ok(client.get(f"/api/bill-payments?bill_id={bill['id']}")) == []


def test_pay_bills_asks_for_the_holds_first(client, seed_accounts, db_session):
    _holds_on(client)
    v = _sub(client)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    row = db_session.get(Vendor, v["id"])
    row.w9_on_file = False
    db_session.commit()
    got = _ok(client.post("/api/bills/apply-program-holds"))
    assert got["enabled"] is True and got["placed"] == 1
    assert got["bills"][0]["id"] == bill["id"]
    assert "No W-9 on file" in got["bills"][0]["hold_reason"]
    assert _ok(client.post("/api/bills/apply-program-holds"))["placed"] == 0


def test_a_released_hold_stays_released_for_the_same_fact(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    rel = _ok(client.post(f"/api/bills/{second['id']}/release-hold"))
    assert rel["on_hold"] is False and rel["hold_placed_by"] is None
    # neither put back nor suggested for the fact let go
    assert rel["hold_suggestions"] == []
    assert _ok(client.post("/api/bills/apply-program-holds"))["placed"] == 0
    edited = _ok(client.put(f"/api/bills/{second['id']}", json={"notes": "ok to pay"}))
    assert edited["on_hold"] is False
    # paying it is a new paid draw on the bill itself: a new fact, a new hold
    _ok(_pay(client, seed_accounts, v["id"], second["id"], amount=400), 201)
    again = _ok(client.get(f"/api/bills/{second['id']}"))
    assert again["on_hold"] is True and "Bill D-2 was paid" in again["hold_reason"]
    assert "D-1" not in again["hold_reason"]


def test_releasing_by_an_edit_sticks_too(client, seed_accounts, seed_customer):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    got = _ok(client.put(f"/api/bills/{second['id']}", json={"on_hold": False}))
    assert got["on_hold"] is False
    assert _ok(client.post("/api/bills/apply-program-holds"))["placed"] == 0


def test_a_persons_hold_is_left_alone(client, seed_accounts, seed_customer):
    _holds_on(client)
    v = _sub(client)
    job = _job(client, seed_customer.id)
    a = _ok(_bill(client, seed_accounts, v["id"], job["id"], "P-1"))
    b = _ok(_bill(client, seed_accounts, v["id"], job["id"], "P-2"))
    _ok(client.post(f"/api/bills/{b['id']}/hold", json={"reason": "Punch list"}))
    _ok(_pay(client, seed_accounts, v["id"], a["id"]), 201)
    got = _ok(client.get(f"/api/bills/{b['id']}"))
    assert got["hold_reason"] == "Punch list" and got["hold_placed_by"] is None


def _user(db_session, role):
    password = secrets.token_urlsafe(16)
    db_session.add(
        User(
            username=f"{role}-1569",
            display_name=role.title(),
            password_hash=auth_service.hash_password(password),
            role=role,
            is_active=True,
        )
    )
    db_session.commit()
    return password


def test_a_token_cannot_release_the_programs_hold_but_a_person_can(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    tok = _ok(
        client.post("/api/tokens", json={"label": "agent-1569", "role": "bookkeeper"}),
        201,
    )
    headers = {"Authorization": f"Bearer {tok['token']}"}
    password = _user(db_session, "bookkeeper")
    reader = _user(db_session, "readonly")
    client.post("/api/auth/logout")

    r = client.post(f"/api/bills/{second['id']}/release-hold", headers=headers)
    assert r.status_code == 403 and "A person signed in" in r.json()["detail"]
    r = client.put(
        f"/api/bills/{second['id']}", json={"on_hold": False}, headers=headers
    )
    assert r.status_code == 403
    r = client.put(
        f"/api/bills/{second['id']}", json={"hold_reason": "mine now"}, headers=headers
    )
    assert r.status_code == 403
    # still held, still the program's
    assert (
        _ok(client.get(f"/api/bills/{second['id']}", headers=headers))["hold_placed_by"]
        == "program"
    )

    # a read-only sign-in can't release any hold
    _ok(
        client.post(
            "/api/auth/login", json={"username": "readonly-1569", "password": reader}
        )
    )
    assert client.post(f"/api/bills/{second['id']}/release-hold").status_code == 403
    client.post("/api/auth/logout")

    # a bookkeeper signed in can
    _ok(
        client.post(
            "/api/auth/login",
            json={"username": "bookkeeper-1569", "password": password},
        )
    )
    got = _ok(client.post(f"/api/bills/{second['id']}/release-hold"))
    assert got["on_hold"] is False

    # a person's own hold stays a token's to release, as before
    client.post("/api/auth/logout")
    _ok(
        client.post(
            f"/api/bills/{second['id']}/hold", json={"reason": "x"}, headers=headers
        )
    )
    _ok(client.post(f"/api/bills/{second['id']}/release-hold", headers=headers))


def test_placing_and_releasing_are_audited_with_who(
    client, seed_accounts, seed_customer, db_session
):
    from tests.test_document_activity_894 import _age

    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _age(db_session)
    _ok(client.post(f"/api/bills/{second['id']}/release-hold"))
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "bills", AuditLog.record_id == second["id"])
        .order_by(AuditLog.id)
        .all()
    )
    placed = [
        r for r in rows if (r.new_values or {}).get("hold_placed_by") == "program"
    ]
    assert placed and placed[0].username
    released = [
        r
        for r in rows
        if r.action == "UPDATE"
        and (r.old_values or {}).get("on_hold") in (True, "true", 1)
        and (r.new_values or {}).get("on_hold") in (False, "false", 0)
    ]
    assert released and released[-1].username
    rel_rows = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name == "bill_hold_releases", AuditLog.action == "INSERT"
        )
        .all()
    )
    assert rel_rows and all(r.username for r in rel_rows)
    events = client.get(
        f"/api/activity?type=bill&id={second['id']}&tz_offset=0"
    ).json()["events"]
    heads = [e for e in events if e["kind"] == "hold"]
    texts = " | ".join(str(e) for e in heads)
    assert "Put on hold by SlowBooks Pro" in texts
    assert "Hold released by" in texts


def test_a_void_ends_the_programs_hold(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(client.post(f"/api/bills/{second['id']}/void"))
    row = db_session.get(Bill, second["id"])
    db_session.refresh(row)
    assert (row.on_hold, row.hold_placed_by, row.hold_facts) == (False, None, None)


# ── docs and the migration ───────────────────────────────────────────────


def test_the_docs_say_it_and_name_no_computed_deadline():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = changelog[
        changelog.index("### v2.33.0") : changelog.index("\n### v2.32.4")
    ]
    assert "(#1569)" in section
    notes = (ROOT / "docs/release-notes/2.33.0.md").read_text(encoding="utf-8")
    assert "## Lien waivers received and payment holds from the paperwork" in notes
    contractor = " ".join(
        (ROOT / "docs/contractor-mode.md").read_text(encoding="utf-8").split()
    )
    assert "Lien waivers received" in contractor
    assert "works out no deadline" in contractor


REVISION = "a1569c3e7d2b"
BELOW = "a7d4e2c9b315"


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
                    "INSERT INTO vendors (id, name, is_active) VALUES (1, 'V', true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO bills (id, bill_number, vendor_id, status, date,"
                    " subtotal, tax_rate, tax_amount, total, amount_paid,"
                    " balance_due, on_hold, hold_reason) VALUES (1, 'B-1', 1,"
                    " 'UNPAID', '2026-10-01', 250, 0, 0, 250, 0, 250, true,"
                    " 'Short shipment')"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert {"hold_placed_by", "hold_facts"} <= {
            c["name"] for c in insp.get_columns("bills")
        }
        assert {"incoming_lien_waivers", "lien_notices", "bill_hold_releases"} <= set(
            insp.get_table_names()
        )
        with engine.begin() as conn:
            # a hold already there stays a person's
            assert conn.execute(
                sa.text("SELECT on_hold, hold_reason, hold_placed_by FROM bills")
            ).fetchall() == [(True, "Short shipment", None)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        insp = sa.inspect(engine)
        assert not {"hold_placed_by", "hold_facts"} & {
            c["name"] for c in insp.get_columns("bills")
        }
        assert not {
            "incoming_lien_waivers",
            "lien_notices",
            "bill_hold_releases",
        } & set(insp.get_table_names())
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT bill_number, on_hold FROM bills")
            ).fetchall() == [("B-1", True)]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_is_the_head():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW
    # union pay runs (#1654) are the head, after the full SSN
    assert script.get_heads() == [
        "a7c3e9f1b5d2"
    ]  # foreign-key indexes on the large tables
    assert script.get_revision("16742564bf34").down_revision == REVISION


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "waivers.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
