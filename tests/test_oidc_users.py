import secrets

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.models.users import User
from tests.test_oidc import configured  # noqa: F401


@pytest.fixture
def books():
    engine = create_engine("sqlite://")
    User.__table__.create(engine)
    with Session(engine) as db:
        db.add(User(username="local", password_hash="!"))
        db.add(
            User(
                username="remote",
                auth_source="oidc",
                password_hash="!",
                oidc_issuer="id",
                oidc_subject="1",
            )
        )
        db.commit()
        yield db


def test_accounts(books):
    assert books.get(User, 1).auth_source == "local"
    books.add(
        User(
            username="duplicate",
            auth_source="oidc",
            password_hash="!",
            oidc_issuer="id",
            oidc_subject="1",
        )
    )
    with pytest.raises(IntegrityError):
        books.flush()


def test_only_local_passwords(books):
    from app.services.auth import is_multi_user, authenticate, hash_password

    assert not is_multi_user(books)
    password = secrets.token_urlsafe(16)
    books.get(User, 2).password_hash = hash_password(password)
    books.get(User, 1).is_active = False
    books.commit()
    assert authenticate(books, password, "remote") is None


def reject_update(books, uid, **changes):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app.routes.users import update_user, UserUpdate

    with pytest.raises(HTTPException) as err:
        update_user(
            uid,
            UserUpdate(**changes),
            SimpleNamespace(session={"role": "admin"}),
            books,
        )
    assert err.value.status_code == 409


def test_recovery(books):
    from app.routes.auth import _active_admins

    assert [u.id for u in _active_admins(books)] == [1]
    reject_update(books, 2, password=secrets.token_urlsafe(16))


def test_external_role(books):
    reject_update(books, 2, role="readonly")


def test_local_admin(books):
    reject_update(books, 1, role="readonly")
    reject_update(books, 1, is_active=False)


def test_local_admin_with_oidc_on(books, configured):  # noqa: F811
    from datetime import date

    test_local_admin(books)
    reject_update(books, 1, expires_on=date.today())


def test_identity(books):
    from app.services.oidc_users import find_identity, username

    assert find_identity(books, "id", "1").id == 2
    assert find_identity(books, "other", "1") is None
    assert username(books, "id", dict(sub="2", preferred_username="LOCAL")).startswith(
        "sso-"
    )


def test_provision(books):
    from app.services.oidc_users import provision

    claims = dict(sub="3", preferred_username="Alice")
    u = provision(books, "id", claims, "readonly")
    books.commit()
    assert (u.username, u.role, u.auth_source) == ("alice", "readonly", "oidc")
    assert provision(books, "id", claims, "readonly").id == u.id


def test_sync(books):
    from app.services.oidc_users import synchronize

    user = books.get(User, 2)
    synchronize(books, user, "readonly")
    synchronize(books, user, "readonly")
    assert (user.role, user.session_version) == ("readonly", 1)
    synchronize(books, user, None)
    assert user.session_version == 2


def test_sign_in(books):
    from app.services.oidc_users import sign_in
    from types import SimpleNamespace
    from datetime import date

    cfg = SimpleNamespace(issuer="id", claim="groups", mapping={"staff": "readonly"})
    claims = dict(sub="1", groups=["staff"])
    user = sign_in(books, cfg, claims)
    assert user.role == "readonly"
    assert sign_in(books, cfg, dict(sub="1")) is None
    assert user.session_version == 2
    user.is_active = False
    assert sign_in(books, cfg, claims) is None
    user.is_active = True
    user.expires_on = date.min
    assert sign_in(books, cfg, claims) is None
