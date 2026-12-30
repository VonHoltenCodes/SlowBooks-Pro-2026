"""A lien waiver received and a lien notice received take the paper with
them (#1897).

The create of either takes `pending_attachments`, as a bill's does (#796):
a file held at POST /api/attachments/pending is named on the create and
becomes the new record's attachment in the same step. An id nobody holds,
or one another sign-in holds, refuses the whole create with the sentence a
bill gives and nothing is written; a create that names no file is as
before; an API token that may record these attaches its own file the same
way.
"""

import io
import secrets
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.attachments import Attachment
from app.models.lien_waivers import IncomingLienWaiver, LienNotice
from app.models.stored_files import KIND_PENDING_ATTACHMENT, StoredFile
from app.models.users import User
from app.services import auth as auth_service
from app.services import pending_attachments

TODAY = date.today()

WAIVER = ("/api/incoming-lien-waivers", "incoming_lien_waiver", IncomingLienWaiver)
NOTICE = ("/api/lien-notices", "lien_notice", LienNotice)
KINDS = pytest.mark.parametrize("kind", [WAIVER, NOTICE], ids=["waiver", "notice"])


def _ok(r, code=201):
    assert r.status_code == code, r.text
    return r.json()


def _paper(name="signed.pdf", data=b"%PDF-1.4 paper 1897"):
    return {"file": (name, io.BytesIO(data), "application/pdf")}


def _hold(client, headers=None, **kw):
    return _ok(
        client.post("/api/attachments/pending", files=_paper(**kw), headers=headers)
    )


@pytest.fixture(name="books")
def books_fixture(client, seed_accounts, seed_customer):
    vendor = _ok(
        client.post(
            "/api/vendors",
            json={"name": "Ridgeline Framing", "vendor_type": "sub"},
        )
    )
    job = _ok(
        client.post(
            "/api/jobs",
            json={"customer_id": seed_customer.id, "name": "Harbor Street addition"},
        )
    )
    return {"vendor_id": vendor["id"], "job_id": job["id"]}


def _body(kind, books, pending=None):
    if kind is WAIVER:
        body = {
            "vendor_id": books["vendor_id"],
            "job_id": books["job_id"],
            "waiver_type": "unconditional_progress",
            "amount": "1000.00",
        }
    else:
        body = {
            "job_id": books["job_id"],
            "vendor_id": books["vendor_id"],
            "notice_kind": _notice_kind(),
            "notice_date": TODAY.isoformat(),
        }
    if pending is not None:
        body["pending_attachments"] = pending
    return body


def _notice_kind():
    from typing import get_args

    from app.schemas.lien_waivers import NoticeKind

    return get_args(NoticeKind)[0]


def _create(client, kind, books, pending=None, headers=None):
    return client.post(kind[0], json=_body(kind, books, pending), headers=headers)


def _attached(client, kind, record_id, headers=None):
    return _ok(
        client.get(f"/api/attachments/{kind[1]}/{record_id}", headers=headers), 200
    )


def _pending_ids(db_session):
    db_session.expire_all()
    return [
        r.token
        for r in db_session.query(StoredFile)
        .filter(StoredFile.kind == KIND_PENDING_ATTACHMENT)
        .all()
    ]


def _nothing_written(db_session, kind):
    db_session.expire_all()
    assert db_session.query(kind[2]).count() == 0
    assert db_session.query(Attachment).count() == 0


def _user(db_session, role):
    word = secrets.token_urlsafe(16)
    db_session.add(
        User(
            username=f"{role}-1897",
            display_name=role.title(),
            password_hash=auth_service.hash_password(word),
            role=role,
            is_active=True,
        )
    )
    db_session.commit()
    c = TestClient(app)
    _ok(
        c.post("/api/auth/login", json={"username": f"{role}-1897", "password": word}),
        200,
    )
    return c


# --- the paper arrives with the record ---------------------------------------


@KINDS
def test_the_create_attaches_the_files_held_for_it(client, db_session, books, kind):
    a = _hold(client, name="signed.pdf", data=b"%PDF page one")
    b = _hold(client, name="back.pdf", data=b"%PDF page two")
    made = _ok(_create(client, kind, books, pending=[a["id"], b["id"]]))
    assert made["attachment_count"] == 2
    listed = _attached(client, kind, made["id"])
    assert sorted(x["filename"] for x in listed) == ["back.pdf", "signed.pdf"]
    assert {x["entity_id"] for x in listed} == {made["id"]}
    # the same bytes, and nothing left waiting
    got = client.get(f"/api/attachments/download/{listed[0]['id']}")
    assert got.status_code == 200
    assert got.content in (b"%PDF page one", b"%PDF page two")
    assert _pending_ids(db_session) == []
    # the record reads back with its count, alone and in the list
    assert _ok(client.get(f"{kind[0]}/{made['id']}"), 200)["attachment_count"] == 2
    assert [r["attachment_count"] for r in _ok(client.get(kind[0]), 200)] == [2]


@KINDS
def test_one_id_named_twice_attaches_once(client, books, kind):
    held = _hold(client)
    made = _ok(_create(client, kind, books, pending=[held["id"], held["id"]]))
    assert made["attachment_count"] == 1
    assert len(_attached(client, kind, made["id"])) == 1


@KINDS
def test_a_create_that_names_no_file_is_as_before(client, db_session, books, kind):
    for pending in (None, []):
        made = _ok(_create(client, kind, books, pending=pending))
        assert made["attachment_count"] == 0
        assert "pending_attachments" not in made
        assert _attached(client, kind, made["id"]) == []
    assert db_session.query(Attachment).count() == 0
    # and the paper can still be attached afterwards, the ordinary way
    r = client.post(f"/api/attachments/{kind[1]}/{made['id']}", files=_paper())
    assert r.status_code in (200, 201), r.text
    assert len(_attached(client, kind, made["id"])) == 1


# --- refused like a bill ------------------------------------------------------


@KINDS
def test_an_id_nobody_holds_is_refused_and_nothing_is_written(
    client, db_session, books, kind
):
    held = _hold(client)
    for unknown in (secrets.token_hex(16), "not-an-id"):
        r = _create(client, kind, books, pending=[held["id"], unknown])
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == pending_attachments.STALE
    _nothing_written(db_session, kind)
    # the good file is kept for the retry
    assert _pending_ids(db_session) == [held["id"]]
    assert (
        _ok(_create(client, kind, books, pending=[held["id"]]))["attachment_count"] == 1
    )


@KINDS
def test_a_file_already_attached_is_not_attached_again(client, db_session, books, kind):
    held = _hold(client)
    first = _ok(_create(client, kind, books, pending=[held["id"]]))
    r = _create(client, kind, books, pending=[held["id"]])
    assert r.status_code == 400
    assert r.json()["detail"] == pending_attachments.STALE
    db_session.expire_all()
    assert db_session.query(kind[2]).count() == 1
    assert len(_attached(client, kind, first["id"])) == 1


@KINDS
def test_another_sign_in_s_file_is_refused(client, db_session, books, kind):
    held = _hold(client)  # the administrator's
    keeper = _user(db_session, "bookkeeper")
    r = _create(keeper, kind, books, pending=[held["id"]])
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == pending_attachments.STALE
    _nothing_written(db_session, kind)
    assert _pending_ids(db_session) == [held["id"]]
    # whose it is can still record with it
    assert (
        _ok(_create(client, kind, books, pending=[held["id"]]))["attachment_count"] == 1
    )


@KINDS
def test_too_many_files_are_refused_with_the_bill_s_sentence(
    client, db_session, books, kind
):
    ids = [
        secrets.token_hex(16) for _ in range(pending_attachments.MAX_PER_DOCUMENT + 1)
    ]
    r = _create(client, kind, books, pending=ids)
    assert r.status_code == 400
    assert r.json()["detail"] == pending_attachments.TOO_MANY
    _nothing_written(db_session, kind)


@KINDS
def test_a_create_refused_for_another_reason_keeps_the_file(
    client, db_session, books, kind
):
    held = _hold(client)
    body = _body(kind, books, pending=[held["id"]])
    body["job_id"] = books["job_id"] + 999
    r = client.post(kind[0], json=body)
    assert r.status_code == 404, r.text
    _nothing_written(db_session, kind)
    assert _pending_ids(db_session) == [held["id"]]


# --- an API token -------------------------------------------------------------


@KINDS
def test_an_api_token_records_one_with_its_paper(client, db_session, books, kind):
    tok = _ok(
        client.post("/api/tokens", json={"label": "agent-1897", "role": "bookkeeper"})
    )
    headers = {"Authorization": f"Bearer {tok['token']}"}
    agent = TestClient(app)
    held = _hold(agent, headers=headers)
    # the administrator's sign-in is not the token's
    r = _create(client, kind, books, pending=[held["id"]])
    assert r.status_code == 400
    assert r.json()["detail"] == pending_attachments.STALE
    _nothing_written(db_session, kind)
    made = _ok(_create(agent, kind, books, pending=[held["id"]], headers=headers))
    assert made["attachment_count"] == 1
    listed = _attached(agent, kind, made["id"], headers=headers)
    assert [x["filename"] for x in listed] == ["signed.pdf"]
    # nor is the administrator's file the token's
    mine = _hold(client)
    r = _create(agent, kind, books, pending=[mine["id"]], headers=headers)
    assert r.status_code == 400
    assert r.json()["detail"] == pending_attachments.STALE


@KINDS
def test_a_read_only_token_records_nothing(client, db_session, books, kind):
    tok = _ok(
        client.post("/api/tokens", json={"label": "reader-1897", "role": "readonly"})
    )
    headers = {"Authorization": f"Bearer {tok['token']}"}
    r = _create(TestClient(app), kind, books, pending=[], headers=headers)
    assert r.status_code == 403, r.text
    _nothing_written(db_session, kind)
