"""Real app routing and SQLite persistence for one-time device enrollment."""

import json
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from concurrent.futures import ThreadPoolExecutor

from app.database import Base
from app.main import app
from app.models.api_tokens import ApiToken
from app.models.mobile_pairing import MobilePairing
from app.services import mobile_pairing

MANAGE = "/api/tokens/mobile-pairings"
EXCHANGE = "/api/mobile-pairing/exchange"


def _create(client):
    response = client.post(
        "https://testserver" + MANAGE, json={"device_name": "Farm phone"}
    )
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    qr = json.loads(result["qr_payload"])
    assert qr["origin"] == "https://testserver"
    assert result["qr_svg_base64"]
    return result, qr


def _exchange(qr, client=None, base="https://testserver"):
    if client is None:
        client = TestClient(app, base_url=base)
    header = {"X-SlowBooks-Company": qr["company_file"]} if qr["company_file"] else {}
    return client.post(
        EXCHANGE,
        headers=header,
        json={"pairing_code": qr["pairing_code"], "company_file": qr["company_file"]},
    )


def test_enroll_replay_and_revoke(client, db_session):
    created, qr = _create(client)
    assert db_session.query(MobilePairing).one().token_hash != qr["pairing_code"]
    result = _exchange(qr)
    assert result.status_code == 201, result.text
    assert result.headers["cache-control"] == "no-store"
    token = result.json()["token"]
    assert token.startswith("sbp_")
    assert _exchange(qr).status_code == 401
    row = db_session.query(ApiToken).one()
    assert row.token_hash != token
    assert row.role == "readonly"
    assert not any(
        (row.allow_backups, row.allow_payroll, row.allow_imports, row.allow_tax_forms)
    )
    c = TestClient(
        app, base_url="https://testserver", headers={"Authorization": "Bearer " + token}
    )
    assert c.get("/api/whoami").status_code == 200
    assert c.get(MANAGE).status_code == 403
    assert c.post("/api/customers", json={"name": "Rejected"}).status_code == 403
    assert (
        client.put(
            "/api/tokens/" + str(row.id), json={"allow_backups": True}
        ).status_code
        == 400
    )
    listed = client.get("https://testserver" + MANAGE).json()
    assert listed[0]["status"] == "active" and "qr_payload" not in listed[0]
    assert token not in json.dumps(listed) and qr["pairing_code"] not in json.dumps(
        listed
    )
    assert (
        client.post(
            "https://testserver" + MANAGE + "/" + created["id"] + "/revoke"
        ).status_code
        == 200
    )
    assert c.get("/api/whoami").status_code == 401


def test_refuse_wrong_origin_cookie_http_and_expired(client, db_session):
    _, qr = _create(client)
    assert _exchange(qr, base="http://testserver").status_code == 400
    assert _exchange(qr, base="https://other.example").status_code == 401
    assert (
        _exchange(
            qr,
            client=TestClient(
                app, base_url="https://testserver", headers={"Cookie": "x=y"}
            ),
        ).status_code
        == 400
    )
    assert (
        _exchange(
            qr,
            client=TestClient(
                app,
                base_url="https://testserver",
                headers={"Authorization": "Bearer x"},
            ),
        ).status_code
        == 400
    )
    row = db_session.query(MobilePairing).one()
    row.expires_at = mobile_pairing.now() - timedelta(seconds=1)
    db_session.commit()
    assert _exchange(qr).status_code == 401
    assert db_session.query(ApiToken).count() == 0


def test_revoke_unused_and_admin_only(client):
    created, qr = _create(client)
    anon = TestClient(app, base_url="https://testserver")
    assert anon.post(MANAGE, json={"device_name": "unauthorized"}).status_code == 401
    assert anon.get(MANAGE).status_code == 401
    assert (
        client.post(
            "https://testserver" + MANAGE + "/" + created["id"] + "/revoke"
        ).status_code
        == 200
    )
    assert _exchange(qr).status_code == 401


def test_company_and_atomic_single_use(tmp_path):
    # A file database, independent connections, competing threads.
    engines = [
        create_engine("sqlite:///" + str(tmp_path / f"company{i}.db")) for i in range(2)
    ]
    try:
        for engine in engines:
            Base.metadata.create_all(engine)
        sessions = [sessionmaker(bind=engine) for engine in engines]
        with sessions[0]() as db:
            _, code = mobile_pairing.create_grant(
                db, "Phone", "A.db", "https://books.example", "operator"
            )
        with sessions[1]() as db:
            assert (
                mobile_pairing.redeem(db, code, "A.db", "https://books.example") is None
            )
        with sessions[0]() as db:
            assert (
                mobile_pairing.redeem(db, code, "B.db", "https://books.example") is None
            )

        def redeem_once():
            with sessions[0]() as db:
                return (
                    mobile_pairing.redeem(db, code, "A.db", "https://books.example")
                    is not None
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(lambda _: redeem_once(), range(2))) == [False, True]
        with sessions[0]() as db:
            assert db.query(ApiToken).count() == 1
    finally:
        for engine in engines:
            engine.dispose()


def test_restore_invalidates_pending_and_issued_devices(client, db_session):
    from app.services.auth import RESTORE_MARK_SETTING
    from app.services.settings_service import set_setting

    _, first = _create(client)
    token = _exchange(first).json()["token"]
    _, pending = _create(client)
    set_setting(db_session, RESTORE_MARK_SETTING, "restored-company-mark")
    db_session.commit()
    assert _exchange(pending).status_code == 401
    bearer = TestClient(app, headers={"Authorization": "Bearer " + token})
    assert bearer.get("/api/whoami").status_code == 401


def test_revoked_creator_and_audit_secret_redaction(client, db_session):
    from app.models.audit import AuditLog
    from app.models.users import User

    _, qr = _create(client)
    row = db_session.query(MobilePairing).one()
    # A grant's maker must still be an administrator when redeemed.
    maker = db_session.query(User).filter_by(username=row.created_by).first()
    assert maker is not None
    maker.is_active = False
    db_session.commit()
    assert _exchange(qr).status_code == 401
    snapshots = repr([entry.__dict__ for entry in db_session.query(AuditLog).all()])
    assert qr["pairing_code"] not in snapshots
    assert row.token_hash not in snapshots
