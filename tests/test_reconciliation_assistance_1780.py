"""#1780: advisory evidence ranking and review never create ledger entries."""

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.banking import BankAccount, BankTransaction
from app.models.transactions import Transaction, TransactionLine
from app.models.attachments import Attachment
from app.models.stored_files import StoredFile


def _feed(db, account):
    feed = BankAccount(name="Checking", account_id=account.id)
    db.add(feed)
    db.flush()
    return feed


def _statement(db, feed, amount, ref=None, payee="Farm Supply", day=5):
    row = BankTransaction(
        bank_account_id=feed.id,
        date=date(2026, 9, day),
        amount=Decimal(amount),
        check_number=ref,
        payee=payee,
        match_status="unmatched",
    )
    db.add(row)
    db.commit()
    return row


def _ledger(client, db, accounts, amount, ref=None, account="1000", day=5):
    response = client.post(
        "/api/banking/transactions",
        json={
            "account_id": accounts[account].id,
            "date": f"2026-09-{day:02d}",
            "amount": amount,
            "category_account_id": accounts[
                "4000" if Decimal(amount) > 0 else "6000"
            ].id,
            "payee": "Farm Supply",
            "check_number": ref,
        },
    )
    assert response.status_code == 201, response.text
    return (
        db.query(TransactionLine)
        .filter_by(
            transaction_id=response.json()["id"], account_id=accounts[account].id
        )
        .one()
    )


def _url(row, suffix="assisted-matches"):
    return f"/api/banking/transactions/{row.id}/{suffix}"


def _decision(client, row, line, decision="approve"):
    return client.post(
        _url(row, "assisted-decision"), json={"line_id": line.id, "decision": decision}
    )


def test_ranks_reference_and_evidence_without_mutation(
    client, db_session, seed_accounts
):
    db = db_session
    feed = _feed(db, seed_accounts["1000"])
    wrong = _ledger(client, db, seed_accounts, "-64.25", "101")
    right = _ledger(client, db, seed_accounts, "-64.25", "102")
    _ledger(client, db, seed_accounts, "-64.25", "102", account="1010")
    file = StoredFile(
        kind="attachment",
        original_name="check.png",
        content_type="image/png",
        size=1,
        data=b"x",
    )
    db.add(file)
    db.flush()
    image = Attachment(
        entity_type="bank_entry",
        entity_id=right.transaction_id,
        filename="check.png",
        file_path=f"stored_files/{file.id}",
        mime_type="image/png",
        stored_file_id=file.id,
    )
    db.add(image)
    row = _statement(db, feed, "-64.25", "102")
    count = db.query(Transaction).count()
    result = client.get(_url(row))
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["ambiguous"] is True
    assert [c["line_id"] for c in data["candidates"]] == [right.id, wrong.id]
    assert data["candidates"][0]["image_attachment_ids"] == [image.id]
    assert data["candidates"][0]["score"] > data["candidates"][1]["score"]
    assert "Matching check/reference number" in data["candidates"][0]["reasons"]
    db.expire_all()
    assert row.transaction_line_id is None and not right.cleared
    assert db.query(Transaction).count() == count
    assert _decision(client, row, wrong, "reject").status_code == 200
    assert _decision(client, row, wrong, "reject").json()["already_applied"]
    rejected = next(
        c
        for c in client.get(_url(row)).json()["candidates"]
        if c["line_id"] == wrong.id
    )
    assert rejected["previous_decision"] == "reject"
    assert _decision(client, row, right).status_code == 200
    assert _decision(client, row, right).json()["already_applied"]
    db.expire_all()
    assert row.transaction_line_id == right.id and right.cleared
    assert db.query(Transaction).count() == count
    events = db.query(AuditLog).filter_by(source="reconciliation_assistance").all()
    assert [e.new_values["assisted_match_decision"] for e in events] == [
        "reject",
        "approve",
    ]
    assert events[-1].new_values["image_attachment_ids"] == [image.id]


def test_grouped_totals_are_exact_and_advisory(client, db_session, seed_accounts):
    db = db_session
    feed = _feed(db, seed_accounts["1000"])
    a = _ledger(client, db, seed_accounts, "10.01")
    b = _ledger(client, db, seed_accounts, "20.02")
    total = _statement(db, feed, "30.03")
    result = client.get(_url(total)).json()
    assert result["groups"] == [
        {
            "statement_ids": [total.id],
            "ledger_line_ids": [a.id, b.id],
            "amount": "30.03",
        }
    ]
    assert _decision(client, total, a).status_code == 409
    big = _ledger(client, db, seed_accounts, "50.05")
    p = _statement(db, feed, "10.04")
    q = _statement(db, feed, "40.01")
    result = client.get(_url(p)).json()
    assert any(
        g["ledger_line_ids"] == [big.id]
        and g["statement_ids"] == [p.id, q.id]
        and g["amount"] == "50.05"
        for g in result["groups"]
    )
    db.expire_all()
    assert not a.cleared and not b.cleared and not big.cleared


def test_revalidation_account_duplicate_and_completed(
    client, db_session, seed_accounts
):
    db = db_session
    feed = _feed(db, seed_accounts["1000"])
    a = _ledger(client, db, seed_accounts, "50")
    other = _ledger(client, db, seed_accounts, "50", account="1010")
    statement = _statement(db, feed, "50")
    duplicate = _statement(db, feed, "50")
    assert _decision(client, statement, other).status_code == 409
    assert _decision(client, statement, a).status_code == 200
    assert _decision(client, duplicate, a).status_code == 409
    recon = client.post(
        "/api/banking/reconciliations",
        json={
            "account_id": seed_accounts["1000"].id,
            "statement_date": "2026-09-30",
            "statement_balance": "50",
        },
    ).json()
    assert (
        client.post(f"/api/banking/reconciliations/{recon['id']}/complete").status_code
        == 200
    )
    assert client.get(_url(duplicate)).json()["candidates"] == []
    assert _decision(client, duplicate, a).status_code == 409


def test_review_dashboard_and_balance_guard(client, db_session, seed_accounts):
    db = db_session
    feed = _feed(db, seed_accounts["1000"])
    line = _ledger(client, db, seed_accounts, "-15.55", "105", day=1)
    _statement(db, feed, "-15.55", "105")
    _statement(db, feed, "-15.55", "105")
    _statement(db, feed, "200", day=30)
    recon = client.post(
        "/api/banking/reconciliations",
        json={
            "account_id": seed_accounts["1000"].id,
            "statement_date": "2026-09-29",
            "statement_balance": "-15.55",
        },
    ).json()
    url = f"/api/banking/reconciliations/{recon['id']}"
    data = client.get(url + "/exceptions").json()
    assert data["register_balance"] == "-15.55"
    assert data["difference"] == "-15.55"
    assert (
        data["outstanding_count"] == 1 and data["outstanding"][0]["line_id"] == line.id
    )
    assert data["outstanding"][0]["age_days"] == 28
    assert data["unmatched_count"] == 2 and data["potential_duplicate_count"] == 2
    assert data["missing_check_image_count"] == 1
    assert client.post(url + "/complete").status_code == 400


def test_bearer_read_only_even_for_bookkeeper(client, db_session, seed_accounts):
    db = db_session
    feed = _feed(db, seed_accounts["1000"])
    a = _ledger(client, db, seed_accounts, "50")
    bt = _statement(db, feed, "50")
    token = client.post(
        "/api/tokens", json={"label": "review-bot", "role": "bookkeeper"}
    ).json()
    with TestClient(app) as bot:
        bot.headers["Authorization"] = "Bearer " + token["token"]
        result = bot.get(_url(bt))
        assert result.status_code == 200, result.text
        assert result.json()["candidates"][0]["image_attachment_ids"] == []
        assert _decision(bot, bt, a).status_code == 403
    db.expire_all()
    assert not a.cleared and bt.transaction_line_id is None


def test_closing_date_and_stale_refusal(client, db_session, seed_accounts):
    db = db_session
    feed = _feed(db, seed_accounts["1000"])
    line = _ledger(client, db, seed_accounts, "-15.00", "101")
    bt = _statement(db, feed, "-15.00", "101")
    assert client.get(_url(bt)).json()["candidates"]
    assert (
        client.put("/api/settings", json={"closing_date": "2026-09-30"}).status_code
        == 200
    )
    assert _decision(client, bt, line).status_code == 403
    db.expire_all()
    assert not line.cleared and bt.transaction_line_id is None


def test_report_aging_reuses_completed_report(client, db_session, seed_accounts):
    old = _ledger(client, db_session, seed_accounts, "-15.00", "101", day=1)
    recon = client.post(
        "/api/banking/reconciliations",
        json={
            "account_id": seed_accounts["1000"].id,
            "statement_date": "2026-11-30",
            "statement_balance": "0",
        },
    ).json()
    url = f"/api/banking/reconciliations/{recon['id']}"
    assert client.post(url + "/complete").status_code == 200
    report = client.get(url + "/report").json()
    assert report["outstanding_aging"]["61–90 days"] == 1
    assert report["uncleared"]["decrease"]["items"][0]["line_id"] == old.id
    from app.services.reconciliation import report_sections

    assert report_sections(report)[-1]["title"] == "Outstanding items by age"


def test_history_and_voided_candidate(client, db_session, seed_accounts):
    db = db_session
    feed = _feed(db, seed_accounts["1000"])
    previous = _ledger(client, db, seed_accounts, "-8.00", "100", day=1)
    old = _statement(db, feed, "-8.00", "100", day=1)
    assert _decision(client, old, previous).status_code == 200
    a = _ledger(client, db, seed_accounts, "-12.00", "101")
    voided = _ledger(client, db, seed_accounts, "-12.00", "102")
    assert (
        client.post(f"/api/banking/entries/{voided.transaction_id}/void").status_code
        == 200
    )
    new = _statement(db, feed, "-12.00", "101")
    result = client.get(_url(new)).json()
    assert [c["line_id"] for c in result["candidates"]] == [a.id]
    assert any(
        "earlier linked statement" in reason
        for reason in result["candidates"][0]["reasons"]
    )
