"""Direct REST agent posting against the real application and ledger."""

from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.request_keys import RequestKey
from app.models.transactions import Transaction


def mint(client, label="AI assistant direct: DuskBot", role="bookkeeper"):
    result = client.post("/api/tokens", json={"label": label, "role": role})
    assert result.status_code == 201, result.text
    token = result.json()
    api = TestClient(app)
    api.headers["Authorization"] = "Bearer " + token["token"]
    return api, token["id"]


def configure(client, mode):
    result = client.put("/api/agents/config", json={"mode": mode})
    assert result.status_code == 200, result.text


def expense(accounts, amount="12.30"):
    return {
        "kind": "expense",
        "data": {
            "date": "2026-12-01",
            "payee": "Test Store",
            "expense_account_id": accounts["6000"].id,
            "paid_from_account_id": accounts["1000"].id,
            "amount": amount,
        },
    }


def journal(accounts, amount="5.00"):
    return {
        "kind": "journal",
        "data": {
            "date": "2026-12-01",
            "description": "Test adjustment",
            "lines": [
                {"account_id": accounts["6000"].id, "debit": amount},
                {"account_id": accounts["1000"].id, "credit": amount},
            ],
        },
    }


def post(api, payload, key="receipt-1"):
    return api.post(
        "/api/agents/transactions", json=payload, headers={"Idempotency-Key": key}
    )


def approve(client, queued):
    assert queued.status_code == 202, queued.text
    result = client.post(f"/api/agents/review/{queued.json()['submission_id']}/approve")
    assert result.status_code == 201, result.text
    return result


def test_disabled_by_default_and_token_cannot_bypass(client, db_session, seed_accounts):
    api, _ = mint(client)
    assert api.get("/api/agents/capabilities").json()["mode"] == "disabled"
    assert post(api, expense(seed_accounts)).status_code == 403
    assert (
        api.post("/api/expenses", json=expense(seed_accounts)["data"]).status_code
        == 403
    )
    assert api.get("/api/accounts").status_code == 200
    assert api.get("/api/customers").status_code == 403
    assert api.put("/api/agents/config", json={"mode": "review"}).status_code == 403
    assert (
        client.put("/api/agents/config", json={"mode": "automatic"}).status_code == 422
    )
    assert db_session.query(Transaction).count() == 0


def test_approved_replay_conflict_and_audit(client, db_session, seed_accounts):
    configure(client, "review")
    api, _ = mint(client)
    payload = expense(seed_accounts)
    first = post(api, payload)
    assert first.status_code == 202, first.text
    assert db_session.query(Transaction).count() == 0
    first = approve(client, first)
    replay = post(api, expense(seed_accounts, "12.3"))
    assert replay.status_code == 201, replay.text
    assert replay.headers["X-Replayed"] == "true"
    assert replay.json() == first.json()
    assert post(api, expense(seed_accounts, "20")).status_code == 409
    txn = db_session.query(Transaction).one()
    assert sum(line.debit for line in txn.lines) == sum(
        line.credit for line in txn.lines
    )
    assert (
        db_session.query(AuditLog)
        .filter_by(
            table_name="transactions", username="token:AI assistant direct: DuskBot"
        )
        .count()
        >= 1
    )


def test_atomic_batch_success_and_rollback(client, db_session, seed_accounts):
    configure(client, "review")
    api, _ = mint(client)
    invalid = journal(seed_accounts)
    invalid["data"]["lines"][1]["credit"] = "4.00"
    batch = {"transactions": [expense(seed_accounts), invalid]}
    response = api.post(
        "/api/agents/transactions/batch",
        json=batch,
        headers={"Idempotency-Key": "batch"},
    )
    assert response.status_code == 202, response.text
    sid = response.json()["submission_id"]
    assert client.post(f"/api/agents/review/{sid}/approve").status_code == 400
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(RequestKey).one().status_code == 202
    assert client.post(f"/api/agents/review/{sid}/reject").status_code == 200
    batch["transactions"][1] = journal(seed_accounts)
    response = approve(
        client,
        api.post(
            "/api/agents/transactions/batch",
            json=batch,
            headers={"Idempotency-Key": "batch-fixed"},
        ),
    )
    assert len(response.json()["results"]) == 2
    assert db_session.query(Transaction).count() == 2


def test_review_queue_and_agent_isolation(client, db_session, seed_accounts):
    configure(client, "review")
    api, _ = mint(client)
    other, _ = mint(client, "AI assistant direct: Grok Bot")
    response = post(api, expense(seed_accounts))
    assert response.status_code == 202, response.text
    sid = response.json()["submission_id"]
    assert db_session.query(Transaction).count() == 0
    assert other.get(f"/api/agents/submissions/{sid}").status_code == 404
    assert api.get("/api/agents/review").status_code == 403
    assert api.post(f"/api/agents/review/{sid}/approve").status_code == 403
    assert client.get("/api/agents/review").json()[0]["submission_id"] == sid
    approved = client.post(f"/api/agents/review/{sid}/approve")
    assert approved.status_code == 201, approved.text
    assert approved.json()["status"] == "posted"
    assert post(api, expense(seed_accounts)).json() == approved.json()
    assert client.post(f"/api/agents/review/{sid}/approve").status_code == 409
    assert db_session.query(Transaction).count() == 1
    assert (
        db_session.query(AuditLog)
        .filter_by(
            table_name="transactions", username="token:AI assistant direct: DuskBot"
        )
        .count()
        >= 1
    )


def test_revoked_token_and_closed_books_block_approval(
    client, db_session, seed_accounts
):
    configure(client, "review")
    api, tid = mint(client)
    queued = post(api, expense(seed_accounts)).json()
    sid = queued["submission_id"]
    assert (
        client.put("/api/settings", json={"closing_date": "2026-12-01"}).status_code
        == 200
    )
    refused = client.post(f"/api/agents/review/{sid}/approve")
    assert refused.status_code == 403, refused.text
    assert api.get(f"/api/agents/submissions/{sid}").json()["status"] == "pending"
    assert (
        client.put(f"/api/tokens/{tid}", json={"is_active": False}).status_code == 200
    )
    assert client.post(f"/api/agents/review/{sid}/approve").status_code == 403
    assert (
        client.post(f"/api/agents/review/{sid}/reject").json()["status"] == "rejected"
    )
    assert db_session.query(Transaction).count() == 0


def test_requires_keys_and_specific_token(client, seed_accounts):
    configure(client, "review")
    agent, tid = mint(client)
    ordinary, _ = mint(client, "ordinary")
    assert post(ordinary, expense(seed_accounts)).status_code == 403
    assert (
        agent.post("/api/agents/transactions", json=expense(seed_accounts)).status_code
        == 400
    )
    assert (
        client.put(
            f"/api/tokens/{tid}", json={"label": "AI assistant general"}
        ).status_code
        == 400
    )
    assert (
        client.put(f"/api/tokens/{tid}", json={"allow_payroll": True}).status_code
        == 400
    )


def test_history_looks_up_accounts_and_flags_voids(client, seed_accounts):
    configure(client, "review")
    api, _ = mint(client)
    first = approve(client, post(api, expense(seed_accounts))).json()["results"][0][
        "id"
    ]
    other = expense(seed_accounts)
    other["data"]["payee"] = "Different merchant"
    approve(client, post(api, other, "different"))
    assert client.post(f"/api/expenses/{first}/void").status_code == 200
    result = api.get("/api/agents/history", params={"q": "Test Store"})
    assert result.status_code == 200, result.text
    entries = result.json()["entries"]
    assert len(entries) == 1
    assert entries[0]["voided"] is True
    assert {line["account_id"] for line in entries[0]["lines"]} == {
        seed_accounts["1000"].id,
        seed_accounts["6000"].id,
    }


def test_pdf_workflow_review_and_dedupe(client, db_session, seed_accounts):
    from app.models.banking import BankAccount, BankTransaction

    feed = BankAccount(name="Checking feed", account_id=seed_accounts["1000"].id)
    db_session.add(feed)
    db_session.commit()
    configure(client, "review")
    api, _ = mint(client)
    sha = "a" * 64
    data = {
        "bank_account_id": feed.id,
        "document_sha256": sha,
        "start_date": "2026-12-01",
        "end_date": "2026-12-31",
        "opening_balance": "1000",
        "closing_balance": "975.40",
        "lines": [
            {"row": 1, "date": "2026-12-01", "amount": "-12.30", "payee": "Test Store"},
            {"row": 2, "date": "2026-12-01", "amount": "-12.30", "payee": "Test Store"},
        ],
    }
    headers = {"Idempotency-Key": sha}
    assert api.get("/api/agents/bank-accounts").status_code == 200
    bad = {**data, "closing_balance": "999"}
    assert (
        api.post("/api/agents/statements", json=bad, headers=headers).status_code == 422
    )
    assert db_session.query(BankTransaction).count() == 0
    imported = api.post("/api/agents/statements", json=data, headers=headers)
    assert imported.status_code == 201, imported.text
    assert imported.json()["imported"] == 2
    staged = imported.json()["rows"]
    assert [row["row"] for row in staged] == [1, 2]
    assert all(row["status"] == "staged" for row in staged)
    assert len({row["statement_id"] for row in staged}) == 2
    assert db_session.query(Transaction).count() == 0
    again = api.post("/api/agents/statements", json=data, headers=headers)
    assert again.headers["X-Replayed"] == "true"
    assert db_session.query(BankTransaction).count() == 2
    lines = api.get(
        "/api/agents/statement-lines",
        params={"bank_account_id": feed.id, "status": "unmatched"},
    ).json()
    assert len(lines) == 2
    assert {line["id"] for line in lines} == {row["statement_id"] for row in staged}
    decisions = [
        {
            "kind": "statement_add",
            "statement_id": line["id"],
            "expected_bank_account_id": feed.id,
            "expected_date": line["date"],
            "expected_amount": line["amount"],
            "data": {"category_account_id": seed_accounts["6000"].id},
        }
        for line in lines
    ]
    queued = api.post(
        "/api/agents/transactions/batch",
        json={"transactions": decisions},
        headers={"Idempotency-Key": "statement-decisions"},
    )
    assert queued.status_code == 202, queued.text
    assert (
        queued.json()["preview"][0]["categories"][0]["id"] == seed_accounts["6000"].id
    )
    assert db_session.query(Transaction).count() == 0
    approved = client.post(
        f"/api/agents/review/{queued.json()['submission_id']}/approve"
    )
    assert approved.status_code == 201, approved.text
    assert db_session.query(Transaction).count() == 2
    assert all(r["match_status"] == "added" for r in approved.json()["results"])
    assert all(
        row.transaction_line_id for row in db_session.query(BankTransaction).all()
    )
    # Same statement sent by another agent cannot be imported twice.
    other, _ = mint(client, "AI assistant direct: OpenBot")
    assert (
        other.post("/api/agents/statements", json=data, headers=headers).headers[
            "X-Replayed"
        ]
        == "true"
    )
    assert db_session.query(BankTransaction).count() == 2


def test_statement_import_matches_existing_booking(client, db_session, seed_accounts):
    from app.models.banking import BankAccount

    feed = BankAccount(name="Checking feed", account_id=seed_accounts["1000"].id)
    db_session.add(feed)
    db_session.commit()
    # Already entered by a bookkeeper; PDF must not book the same expense.
    assert (
        client.post("/api/expenses", json=expense(seed_accounts)["data"]).status_code
        == 201
    )
    configure(client, "review")
    api, _ = mint(client)
    sha = "b" * 64
    data = {
        "bank_account_id": feed.id,
        "document_sha256": sha,
        "start_date": "2026-12-01",
        "end_date": "2026-12-31",
        "opening_balance": "100",
        "closing_balance": "87.70",
        "lines": [
            {"row": 1, "date": "2026-12-01", "amount": "-12.30", "payee": "Test Store"}
        ],
    }
    response = api.post(
        "/api/agents/statements", json=data, headers={"Idempotency-Key": sha}
    )
    assert response.status_code == 201, response.text
    assert response.json()["matched"] == 0
    line = api.get(
        "/api/agents/statement-lines", params={"bank_account_id": feed.id}
    ).json()[0]
    candidates = api.get(f"/api/agents/statement-lines/{line['id']}/candidates").json()
    assert len(candidates) == 1
    requested = {
        "kind": "statement_match",
        "statement_id": line["id"],
        "expected_bank_account_id": feed.id,
        "expected_date": line["date"],
        "expected_amount": line["amount"],
        "data": {"line_id": candidates[0]["line_id"]},
    }
    queued = post(api, requested, "match-1")
    assert queued.status_code == 202, queued.text
    assert queued.json()["preview"][0]["match"]["line_id"] == candidates[0]["line_id"]
    approved = client.post(
        f"/api/agents/review/{queued.json()['submission_id']}/approve"
    )
    assert approved.status_code == 201, approved.text
    assert db_session.query(Transaction).count() == 1


def test_confidence_recent_consistent_history(client, seed_accounts, db_session):
    from app.models.banking import BankAccount, BankTransaction
    from datetime import date
    from decimal import Decimal

    feed = BankAccount(name="Checking feed", account_id=seed_accounts["1000"].id)
    db_session.add(feed)
    db_session.commit()
    # More recent repeated examples for one account; older contradictory one.
    for day, category in [
        ("2026-11-28", "6000"),
        ("2026-11-27", "6000"),
        ("2026-11-26", "6000"),
        ("2025-12-02", "6100"),
    ]:
        payload = expense(seed_accounts)["data"]
        payload.update(date=day, expense_account_id=seed_accounts[category].id)
        assert client.post("/api/expenses", json=payload).status_code == 201
    line = BankTransaction(
        bank_account_id=feed.id,
        date=date(2026, 12, 1),
        amount=Decimal("-12.30"),
        payee="Test Store",
        match_status="unmatched",
    )
    db_session.add(line)
    db_session.commit()
    api, _ = mint(client)
    response = api.get(f"/api/agents/statement-lines/{line.id}/suggestions")
    assert response.status_code == 200, response.text
    result = response.json()["suggestions"]
    assert result[0]["account_id"] == seed_accounts["6000"].id
    assert result[0]["similar_count"] == 3
    assert result[0]["confidence"] > result[1]["confidence"]
    assert result[0]["most_recent"] == "2026-11-28"


def test_statement_approval_rejects_changed_review_fields(
    client, db_session, seed_accounts
):
    from app.models.banking import BankAccount, BankTransaction
    from datetime import date
    from decimal import Decimal

    feed = BankAccount(name="Checking feed", account_id=seed_accounts["1000"].id)
    db_session.add(feed)
    db_session.flush()
    row = BankTransaction(
        bank_account_id=feed.id,
        date=date(2026, 12, 1),
        amount=Decimal("-12.30"),
        payee="Test Store",
        match_status="unmatched",
    )
    db_session.add(row)
    db_session.commit()
    configure(client, "review")
    api, _ = mint(client)
    request = {
        "kind": "statement_add",
        "statement_id": row.id,
        "expected_bank_account_id": feed.id,
        "expected_date": "2026-12-01",
        "expected_amount": "-12.30",
        "data": {"category_account_id": seed_accounts["6000"].id},
    }
    queued = post(api, request, "changed-row")
    assert queued.status_code == 202, queued.text
    assert queued.json()["preview"][0]["ledger_account_id"] == seed_accounts["1000"].id
    row.payee = "Different Store"
    db_session.commit()
    sid = queued.json()["submission_id"]
    result = client.post(f"/api/agents/review/{sid}/approve")
    assert result.status_code == 409, result.text
    assert db_session.query(Transaction).count() == 0
    assert api.get(f"/api/agents/submissions/{sid}").json()["status"] == "pending"


def test_actual_pdf_upload_digest_and_replay(client, db_session, seed_accounts):
    import hashlib
    import json

    from app.models.banking import BankAccount, BankTransaction
    from app.routes.agents import MAX_PDF_BYTES

    feed = BankAccount(name="Checking feed", account_id=seed_accounts["1000"].id)
    db_session.add(feed)
    db_session.commit()
    configure(client, "review")
    api, _ = mint(client)
    # The endpoint hashes opaque bytes, never executes or renders the PDF.
    pdf = b"%PDF-1.7\nstatement fixture\n%%EOF\n"
    sha = hashlib.sha256(pdf).hexdigest()
    data = {
        "bank_account_id": feed.id,
        "document_sha256": sha,
        "start_date": "2026-12-01",
        "end_date": "2026-12-31",
        "opening_balance": "100",
        "closing_balance": "90",
        "lines": [{"row": 1, "date": "2026-12-01", "amount": "-10", "payee": "Supply"}],
    }

    def upload(content, extracted=data):
        return api.post(
            "/api/agents/statements/pdf",
            data={"statement": json.dumps(extracted)},
            files={"file": ("statement.pdf", content, "application/pdf")},
            headers={"Idempotency-Key": sha},
        )

    assert upload(b"not a PDF").status_code == 422
    assert upload(pdf + b"modified").status_code == 422
    assert upload(pdf, {**data, "closing_balance": "99"}).status_code == 422
    assert upload(pdf + b"x" * MAX_PDF_BYTES).status_code == 413
    assert db_session.query(BankTransaction).count() == 0
    result = upload(pdf)
    assert result.status_code == 201, result.text
    assert result.json()["document_sha256"] == sha
    assert result.json()["closing_balance"] == "90"
    assert upload(pdf).headers["X-Replayed"] == "true"
    assert (
        api.post(
            "/api/agents/statements", json=data, headers={"Idempotency-Key": sha}
        ).headers["X-Replayed"]
        == "true"
    )
    assert db_session.query(BankTransaction).count() == 1
    assert db_session.query(Transaction).count() == 0
    assert (
        db_session.query(AuditLog)
        .filter_by(table_name="agent_statement_imports")
        .count()
        == 1
    )


def photo_bytes(color):
    import io
    from PIL import Image

    image = Image.new("RGB", (40, 20), color)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_check_photos_follow_approved_item_and_are_audited(
    client, db_session, seed_accounts
):
    import hashlib

    from app.models.attachments import Attachment
    from app.models.stored_files import StoredFile

    configure(client, "review")
    api, _ = mint(client)
    other, _ = mint(client, "AI assistant direct: OpenBot")
    queued = post(api, expense(seed_accounts))
    sid = queued.json()["submission_id"]
    path = f"/api/agents/submissions/{sid}/items/0/check-images"
    front = photo_bytes("white")
    back = photo_bytes("gray")

    def upload(agent, content, url=path):
        return agent.post(
            url,
            files={"file": ("check.png", content, "image/png")},
            headers={"Idempotency-Key": hashlib.sha256(content).hexdigest()},
        )

    assert upload(other, front).status_code == 404
    assert upload(api, b"fake image").status_code == 422
    assert upload(api, front, path.replace("/items/0/", "/items/1/")).status_code == 404
    arrived = upload(api, front)
    assert arrived.status_code == 201, arrived.text
    photo_id = arrived.json()["id"]
    assert upload(api, front).json()["id"] == photo_id
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(Attachment).count() == 1
    pending = client.get("/api/agents/review").json()[0]["check_images"]
    assert pending[0]["id"] == photo_id and pending[0]["item_index"] == 0
    download = f"/api/agents/review/{sid}/check-images/{photo_id}"
    assert client.get(download).content == front
    assert api.get(download).status_code == 403
    assert client.get(f"/api/attachments/download/{photo_id}").status_code == 404

    approved = approve(client, queued)
    txn_id = approved.json()["results"][0]["id"]
    attachments = client.get(f"/api/attachments/check_image/{txn_id}").json()
    assert attachments[0]["id"] == photo_id
    assert client.get(f"/api/attachments/download/{photo_id}").content == front
    assert upload(api, front).json()["id"] == photo_id
    assert upload(api, back).status_code == 201
    assert db_session.query(StoredFile).count() == 2
    assert db_session.query(Transaction).count() == 1
    # A person can attach another check picture directly to the register.
    camera = client.post(
        f"/api/attachments/check_image/{txn_id}",
        files={"file": ("camera.png", photo_bytes("black"), "image/png")},
    )
    assert camera.status_code == 201, camera.text
    assert (
        client.post(
            "/api/attachments/check_image/99999",
            files={"file": ("camera.png", front, "image/png")},
        ).status_code
        == 404
    )
    entries = db_session.query(AuditLog).filter_by(table_name="check_images").all()
    assert any(
        entry.action == "UPDATE"
        and entry.new_values["transaction_id"] == txn_id
        and entry.new_values["sha256"] == hashlib.sha256(front).hexdigest()
        for entry in entries
    )
