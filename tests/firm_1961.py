"""A made-up firm's install for the firm profile tests (#1961): a data
folder of its own with real company files (made the way + New Company makes
them), optionally a firm profile, served the way the desktop app or a Server
Edition host serves them. Not a test module; the passwords are made up each
run.
"""

from contextlib import contextmanager
from types import SimpleNamespace

from sqlalchemy.orm import sessionmaker

import app.database as db_module
from app.database import CompanySession
from app.main import app
from app.services import auth as auth_service
from app.services import company_file, company_service, firm_store, served_companies
from tests import made_up

FIRM_NAME = "Lantern Hill Bookkeeping"


class Clock:
    def __init__(self, at=1_800_000_000.0):
        self.at = at

    def __call__(self):
        return self.at


@contextmanager
def host(
    tmp_path,
    monkeypatch,
    *,
    firm=True,
    staff=(("lee", "bookkeeper"),),
    companies=("Alpha Hardware", "Bravo Food Pantry"),
    served=True,
    codes_saved=True,
    window=False,
):
    """An install in ``tmp_path``: with ``firm``, a firm profile whose
    administrator is "morgan" plus ``staff``; then the companies, the first
    being the one the server was started for. ``served`` is a Server Edition
    host (every company), else the desktop's one company. Each administrator
    has been shown their recovery codes and said they saved them (the
    codes are in ``codes``), unless ``codes_saved`` is False.

    ``window`` is the desktop app's own window serving a firm's install
    (app/services/firm_window.py): a loopback server the launcher started
    on the firm's home file with this run's window secret (``secret``), so
    every company is another one it serves and ``companies`` may be empty."""
    import secrets as _secrets

    from app.services import desktop_window, firm_window

    secret = ""
    if window:
        served = False
        url = firm_window.home_url(tmp_path)
        secret = _secrets.token_urlsafe(32)
        monkeypatch.setenv(firm_window.ENV, "1")
        monkeypatch.setenv(desktop_window.SECRET_ENV, secret)
        monkeypatch.delenv(desktop_window.RECOVERY_OPENED_ENV, raising=False)
    else:
        started = company_service.company_filename_for(companies[0])
        url = "sqlite:///" + (tmp_path / "companies" / started).as_posix()
        monkeypatch.delenv(firm_window.ENV, raising=False)
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1" if served else "0")
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    for module in (
        "app.database",
        "app.services.served_companies",
        "app.services.company_service",
        "app.services.backup_service",
        "app.services.firm_store",
        "app.services.firm_window",
    ):
        monkeypatch.setattr(f"{module}.DATABASE_URL", url)
    from app.services import backup_service

    monkeypatch.setattr(backup_service, "BACKUP_DIR", tmp_path / "backups")
    (tmp_path / "backups").mkdir()
    clock = Clock()
    monkeypatch.setattr(firm_store, "clock", clock)
    firm_store.forget_cache()
    served_companies._manifest_cache.update(stamp=None, rows=[])
    # The tests change a company's rows behind the server's back, so the
    # list of companies a person is offered is asked for afresh each time;
    # tests/test_firm_across_companies_1961.py pins what is kept and when
    # it is dropped.
    from app.services import firm_users

    monkeypatch.setattr(firm_users, "GRANTS_KEPT_SECONDS", 0.0)
    firm_users.forget_grants()

    if window:
        import app.config as config

        # the launcher's child has the home file as its DATABASE_URL, and
        # no key: the home file is never encrypted
        monkeypatch.setattr(config, "DATABASE_URL", url)
        monkeypatch.delenv(company_file.KEY_ENV, raising=False)
        monkeypatch.delenv(company_file.SECRET_ENV, raising=False)
        # as the launcher does before it starts the window's server
        home = firm_window.ensure_home(tmp_path)
        if not home.exists():
            company_service._migrate_to_head(url)

    passwords = {}
    codes = {}
    if firm:
        passwords["morgan"] = made_up.password()
        firm_store.create(FIRM_NAME, "morgan", "Morgan Reyes", passwords["morgan"])
        for username, role in staff:
            firm_store.add_person("morgan", username, "", role)
            passwords[username] = made_up.password()
            firm_store.set_own_password(username, passwords[username])
        if codes_saved:
            for username in firm_store.admin_usernames():
                codes[username] = firm_store.make_recovery_codes(username, saved=True)
    files = []
    for name in companies:
        made = company_service.manifest_create_company(name)
        assert made["success"], made
        files.append(made["file"])

    from app.services.audit import register_audit_hooks

    # through the library the app opens company files with: two SQLite
    # libraries on one file in one process undo each other's file locks
    engine = company_file.create_sqlite_engine(url)
    db_module.enable_sqlite_tuning(engine)
    factory = sessionmaker(
        class_=CompanySession, autocommit=False, autoflush=False, bind=engine
    )
    register_audit_hooks(factory)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    app.dependency_overrides.clear()
    auth_service.forget_company_ids()
    try:
        yield SimpleNamespace(
            dir=tmp_path,
            files=files,
            passwords=passwords,
            clock=clock,
            url=url,
            codes=codes,
            secret=secret,
        )
    finally:
        db_module.forget_company_engines()
        engine.dispose()
        auth_service.forget_company_ids()
        served_companies._manifest_cache.update(stamp=None, rows=[])
        firm_store.forget_cache()


@contextmanager
def company(install, filename):
    """A session in one of the install's company files."""
    path = install.dir / "companies" / filename
    engine = company_file.create_sqlite_engine("sqlite:///" + path.as_posix())
    try:
        with sessionmaker(bind=engine)() as db:
            yield db
    finally:
        engine.dispose()


def add_local_user(install, filename, username, role="readonly") -> str:
    """One of the company's own users; returns the made-up password."""
    from app.models.users import User
    from app.services.auth import hash_password

    password = made_up.password()
    with company(install, filename) as db:
        db.add(
            User(
                username=username,
                display_name=username.title(),
                password_hash=hash_password(password),
                role=role,
                is_active=True,
            )
        )
        db.commit()
    return password


def users_of(install, filename) -> list[tuple]:
    from app.models.users import User

    with company(install, filename) as db:
        return [
            (u.username, u.auth_source, u.role, u.is_active, u.password_hash)
            for u in db.query(User).order_by(User.username).all()
        ]


def save_codes(client):
    """What the page does for a firm administrator who is owed their
    recovery codes: asks for the set, then says they were saved. Returns
    (the ten codes, the answer to "saved")."""
    made = client.post("/api/auth/firm/recovery-codes", json={})
    assert made.status_code == 200, made.text
    said = client.post("/api/auth/firm/recovery-codes/saved")
    assert said.status_code == 200, said.text
    return made.json()["codes"], said.json()
