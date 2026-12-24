"""Check evidence matches only an existing posting and survives removal."""

from datetime import date
from decimal import Decimal
import hashlib
import io

import pytest
from PIL import Image

from app.models.audit_evidence import AuditEvidence
from app.models.audit import AuditLog
from app.models.banking import BankTransaction
from app.models.stored_files import StoredFile
from app.models.transactions import Transaction
from app.services.ofx_import import import_transactions
from app.services import file_store


@pytest.fixture
def photo():
    buff = io.BytesIO()
    Image.new("RGB", (12, 12), "white").save(buff, format="PNG")
    return buff.getvalue()


def _expense(
    client,
    accounts,
    *,
    ref="561",
    day="2026-09-01",
    amount="25.00",
    vendor="Farm Supply",
):
    v = client.post("/api/vendors", json={"name": vendor}).json()
    response = client.post(
        "/api/expenses",
        json={
            "date": day,
            "vendor_id": v["id"],
            "expense_account_id": accounts["6000"].id,
            "paid_from_account_id": accounts["1000"].id,
            "amount": amount,
            "reference": ref,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _photo(client, id, photo):
    r = client.post(
        f"/api/attachments/expense/{id}",
        files={"file": ("original.png", photo, "image/png")},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _feed(client, accounts):
    response = client.post(
        "/api/banking/accounts",
        json={"name": "Check feed", "account_id": accounts["1000"].id},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _import(
    db, feed, *, ref="561", payee="Farm Supply", amount="-25.00", fitid="check-561"
):
    return import_transactions(
        db,
        feed,
        [
            {
                "fitid": fitid,
                "date": date(2026, 9, 20),
                "amount": Decimal(amount),
                "payee": payee,
                "memo": "",
                "check_number": ref,
            }
        ],
    )


def test_original_photo_matches_after_five_day_window_without_posting(
    client, db_session, seed_accounts, photo
):
    txn = _expense(client, seed_accounts)
    original = _photo(client, txn, photo)
    feed = _feed(client, seed_accounts)
    before = db_session.query(Transaction).count()
    result = _import(db_session, feed)
    assert result["matched"] == 1
    row = db_session.query(BankTransaction).one()
    assert row.transaction_id == txn and row.match_status == "auto"
    assert db_session.query(Transaction).count() == before
    # Mimic PR #1766's exact posted evidence entity type using its same service.
    cleared = file_store.add_attachment(
        db_session,
        entity_type="check_image",
        entity_id=txn,
        filename="cleared.png",
        content_type="image/png",
        data=photo + b"\x00",
    )
    db_session.commit()
    response = client.get(f"/api/banking/transactions/{row.id}/check-evidence")
    assert response.status_code == 200
    assert response.json()["original_photos"][0]["id"] == original
    assert response.json()["additional_check_photos"][0]["id"] == cleared.id
    assert _import(db_session, feed)["imported"] == 0
    assert db_session.query(Transaction).count() == before


@pytest.mark.parametrize(
    "ref,payee",
    [("999", "Farm Supply"), ("561", "Other Vendor"), (None, "Farm Supply")],
)
def test_conflicting_or_missing_check_data_stays_in_review(
    client, db_session, seed_accounts, photo, ref, payee
):
    txn = _expense(client, seed_accounts)
    _photo(client, txn, photo)
    feed = _feed(client, seed_accounts)
    assert _import(db_session, feed, ref=ref, payee=payee)["matched"] == 0
    row = db_session.query(BankTransaction).one()
    choices = client.get(f"/api/banking/transactions/{row.id}/candidates").json()
    assert choices[0]["check_evidence"]["requires_review"]
    assert row.transaction_id is None


def test_retention_preserves_original_hash_and_bytes_after_removal(
    client, db_session, seed_accounts, photo
):
    txn = _expense(client, seed_accounts)
    attachment = _photo(client, txn, photo)
    original = db_session.query(AuditEvidence).one()
    assert original.sha256 == hashlib.sha256(photo).hexdigest()
    assert original.actor and original.uploaded_at
    assert client.delete(f"/api/attachments/{attachment}").status_code == 200
    assert client.get(f"/api/attachments/download/{attachment}").status_code == 404
    archived = client.get("/api/attachments/retained").json()
    assert archived[0]["active"] is False
    assert archived[0]["sha256"] == original.sha256
    assert (
        client.get(f"/api/attachments/retained/{original.id}/download").content == photo
    )
    assert (
        db_session.query(AuditLog)
        .filter_by(table_name="audit_evidence", record_id=original.id)
        .count()
        >= 2
    )
    # Corruption of the original bytes must not return a misleading download.
    stored = db_session.get(StoredFile, original.stored_file_id)
    stored.data = b"corrupted"
    db_session.commit()
    assert (
        client.get(f"/api/attachments/retained/{original.id}/download").status_code
        == 409
    )


def test_ambiguous_exact_reference_requires_human_match(
    client, db_session, seed_accounts, photo
):
    first = _expense(client, seed_accounts, vendor="First", day="2026-09-01")
    second = _expense(
        client, seed_accounts, vendor="Second", ref="562", day="2026-09-10"
    )
    # Imported legacy books may contain duplicate references.
    db_session.get(Transaction, second).reference = "561"
    db_session.commit()
    _photo(client, first, photo)
    _photo(client, second, photo)
    feed = _feed(client, seed_accounts)
    assert _import(db_session, feed, payee="CHECK")["matched"] == 0
    row = db_session.query(BankTransaction).one()
    candidates = client.get(f"/api/banking/transactions/{row.id}/candidates").json()
    assert len(candidates) == 2
    assert all(c["check_evidence"]["requires_review"] for c in candidates)
    attempt = client.post(
        f"/api/banking/transactions/{row.id}/add",
        json={"category_account_id": seed_accounts["6000"].id},
    )
    assert attempt.status_code == 409, attempt.text
    match = client.post(
        f"/api/banking/transactions/{row.id}/match",
        json={"line_id": candidates[0]["line_id"]},
    )
    assert match.status_code == 200
    assert match.json()["match_status"] == "manual"


def test_retention_admin_and_company_isolation(
    client, db_session, seed_accounts, photo
):
    from fastapi import HTTPException, Request
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database import Base
    from app.routes.attachments import list_retained, download_retained

    txn = _expense(client, seed_accounts)
    _photo(client, txn, photo)
    evidence_id = db_session.query(AuditEvidence).one().id

    def request(role, token=False):
        return Request(
            {
                "type": "http",
                "session": {"role": role},
                "state": {"token_principal": {"role": role}} if token else {},
            }
        )

    for who in (request("bookkeeper"), request("admin", True)):
        with pytest.raises(HTTPException) as exc:
            list_retained(who, 0, db_session)
        assert exc.value.status_code == 403
        with pytest.raises(HTTPException) as exc:
            download_retained(evidence_id, who, db_session)
        assert exc.value.status_code == 403
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as other:
        assert list_retained(request("admin"), 0, other) == []
        with pytest.raises(HTTPException) as exc:
            download_retained(evidence_id, request("admin"), other)
        assert exc.value.status_code == 404
    engine.dispose()


def test_default_candidate_window_includes_late_photographed_record(
    client, db_session, seed_accounts, photo
):
    txn = _expense(client, seed_accounts, day="2026-08-01")
    _photo(client, txn, photo)
    feed = _feed(client, seed_accounts)
    # Named payee differs: human (or agent proposing for human) sees the
    # older candidate despite the default 30-day window, but not auto-linked.
    assert _import(db_session, feed, payee="Other")["matched"] == 0
    row = db_session.query(BankTransaction).one()
    candidates = client.get(f"/api/banking/transactions/{row.id}/candidates").json()
    assert len(candidates) == 1 and candidates[0]["transaction_id"] == txn
    assert candidates[0]["check_evidence"]["requires_review"]
