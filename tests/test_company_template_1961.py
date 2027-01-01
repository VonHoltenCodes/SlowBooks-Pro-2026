"""A new company started from a template company (#1961, stage 3).

The new company gets the template's chart of accounts, items, classes,
terms, document choices and feature switches, and nothing that was entered
in the template: no transaction, customer, user, token, secret or identity.

What is copied is an allow-list (app/services/company_template.py). The
first tests here are the guard on it: a table, a column or a setting that
is on neither the copy list nor a never-copied list fails, so whoever adds
one decides which it is.

The rest serve real company files from a temporary data folder, through
the app's own get_db and SessionLocal.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.database as db_module
from app.database import Base, CompanySession
from app.main import app
from app.models.settings import DEFAULT_SETTINGS
from app.services import auth as auth_service
from app.services import company_service, served_companies
from app.services import company_template as ct
from app.services import settings_service
from tests import made_up

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# The guard on the lists
# ---------------------------------------------------------------------------


def _tables():
    import app.models  # noqa: F401

    return Base.metadata.tables


def test_every_table_is_on_the_copy_list_or_the_never_copied_list():
    tables = set(_tables())
    copied = set(ct.COPIED_TABLES)
    never = set(ct.NEVER_COPIED_TABLES) | set(ct.KEPT_FROM_NEW_COMPANY)
    undecided = tables - copied - never
    assert not undecided, (
        "New table(s) with no decision: put each in COPIED_TABLES or "
        f"NEVER_COPIED_TABLES in app/services/company_template.py: {sorted(undecided)}"
    )
    assert not copied & never
    # a list that names a table the schema no longer has is out of date
    assert not (copied | set(ct.NEVER_COPIED_TABLES)) - tables


def test_every_column_of_a_copied_table_is_copied_or_left_fresh():
    for name, spec in ct.COPIED_TABLES.items():
        columns = {c.name for c in _tables()[name].columns}
        listed = set(spec.columns) | set(spec.fresh)
        assert columns - listed == set(), (
            f"{name} has new column(s) with no decision: put each in the "
            f"table's columns (copied) or fresh (not copied): {sorted(columns - listed)}"
        )
        assert listed - columns == set(), (name, sorted(listed - columns))
        assert not set(spec.columns) & set(spec.fresh), name


def test_a_copied_link_points_only_into_a_copied_table():
    """Rows keep their ids, so a copied column that names another row must
    name one that was copied with it."""
    for name, spec in ct.COPIED_TABLES.items():
        table = _tables()[name]
        for column in spec.columns:
            for fk in table.c[column].foreign_keys:
                assert fk.column.table.name in ct.COPIED_TABLES, (name, column)


def test_every_stored_figure_is_left_fresh():
    assert "balance" in ct.COPIED_TABLES["accounts"].fresh
    assert {"quantity_on_hand", "avg_cost", "stripe_product_id"} <= set(
        ct.COPIED_TABLES["items"].fresh
    )
    assert "donor_name" in ct.COPIED_TABLES["classes"].fresh


def _written_setting_keys() -> set[str]:
    """Every settings key the app's own code names in a write or a read by
    its literal name."""
    patterns = [
        r'set_setting\(\s*[\w.]+,\s*"([a-z0-9_]+)"',
        r'get_setting_raw\(\s*[\w.]+,\s*"([a-z0-9_]+)"',
        r'Settings\(\s*key="([a-z0-9_]+)"',
        r'Settings\.key\s*==\s*"([a-z0-9_]+)"',
        r'^SETTING_[A-Z_]+ = "([a-z0-9_]+)"',
    ]
    found = set()
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            found.update(re.findall(pattern, text, re.M))
    return found


def test_every_setting_is_on_the_copy_list_or_a_never_copied_list():
    known = set(DEFAULT_SETTINGS) | _written_setting_keys()
    undecided = sorted(k for k in known if not ct.setting_is_decided(k))
    assert not undecided, (
        "New setting(s) with no decision: put each in COPIED_SETTINGS or "
        f"NEVER_COPIED_SETTINGS in app/services/company_template.py: {undecided}"
    )


def test_the_two_settings_lists_do_not_overlap():
    assert not ct.COPIED_SETTINGS & ct.NEVER_COPIED_SETTINGS
    for key in ct.COPIED_SETTINGS:
        assert not key.startswith(ct.NEVER_COPIED_SETTING_PREFIXES), key
        assert ct.setting_is_copied(key), key
    for prefix in ct.COPIED_SETTING_PREFIXES:
        assert not prefix.startswith(ct.NEVER_COPIED_SETTING_PREFIXES), prefix


def test_no_secret_is_on_the_copy_list():
    secrets = (
        settings_service.ENCRYPTED_SETTINGS_KEYS
        | settings_service._SENSITIVE_KEYS
        | settings_service.FEED_STATE_KEYS
        | set(settings_service.RETIRED_SETTINGS_KEYS)
    )
    from app.routes.settings import SECRET_KEYS

    secrets |= set(SECRET_KEYS)
    for key in secrets:
        assert not ct.setting_is_copied(key), key
        assert ct.setting_is_decided(key), key
    shaped = re.compile(r"password|secret|token|api_key|_key$|credential|_hash$")
    assert not [k for k in ct.COPIED_SETTINGS if shaped.search(k)]


def test_no_identity_or_counter_is_on_the_copy_list():
    for key in DEFAULT_SETTINGS:
        if key.startswith("company_") and key not in (
            "company_type",
            "company_logo_in_app",
        ):
            assert not ct.setting_is_copied(key), key
    for key in ("invoice_next_number", "estimate_next_number", "closing_date"):
        assert not ct.setting_is_copied(key)
    for key in ("display_name", "entity_type", "operator_name", "operator_email"):
        assert not ct.setting_is_copied(key)


# ---------------------------------------------------------------------------
# Real company files
# ---------------------------------------------------------------------------


def _open(data, filename):
    return create_engine("sqlite:///" + (data / "companies" / filename).as_posix())


def _rows(data, filename, sql):
    engine = _open(data, filename)
    try:
        with engine.connect() as conn:
            return conn.exec_driver_sql(sql).fetchall()
    finally:
        engine.dispose()


def _setting(data, filename, key):
    found = _rows(data, filename, f"SELECT value FROM settings WHERE key = '{key}'")
    return found[0][0] if found else None


def _add_user(db, username, password, role):
    from app.models.users import User
    from app.services.auth import hash_password

    db.add(
        User(
            username=username,
            display_name=username.title(),
            password_hash=hash_password(password),
            role=role,
            is_active=True,
        )
    )


def _dress_template(data, filename, users):
    """Make the company a firm's standard, and put in it everything that
    must stay behind."""
    from app.models.accounts import Account, AccountType
    from app.models.classes import TxnClass
    from app.models.contacts import Customer, Vendor
    from app.models.email_templates import EmailTemplate
    from app.models.items import Item, ItemType
    from app.models.payment_terms import PaymentTerm
    from app.services.auth import set_password
    from app.services.settings_service import set_setting

    engine = _open(data, filename)
    try:
        with Session(engine) as db:
            fees = Account(
                name="Advisory Fees",
                account_number="4110",
                account_type=AccountType.INCOME,
                is_system=False,
            )
            old = Account(
                name="Retired Line",
                account_number="4190",
                account_type=AccountType.INCOME,
                is_active=False,
                is_system=False,
            )
            db.add_all([fees, old])
            db.flush()
            sub = Account(
                name="Advisory Fees: Monthly",
                account_number="4111",
                account_type=AccountType.INCOME,
                parent_id=fees.id,
                is_system=False,
            )
            db.add(sub)
            # a balance the copy must not carry
            cash = db.query(Account).filter(Account.account_number == "1000").first()
            if cash is not None:
                cash.balance = Decimal("1234.56")
            db.add(
                Item(
                    name="Monthly Bookkeeping",
                    code="BK-M",
                    item_type=ItemType.SERVICE,
                    rate=Decimal("450.00"),
                    cost=Decimal("0"),
                    income_account_id=fees.id,
                    is_taxable=False,
                    quantity_on_hand=Decimal("7"),
                    avg_cost=Decimal("3.25"),
                    stripe_product_id="prod_" + made_up.password(),
                )
            )
            db.add(TxnClass(name="Tax Season", donor_name="A Person"))
            db.add(PaymentTerm(name="Net 21", kind="net", net_days=21))
            db.add(
                EmailTemplate(
                    name="Firm invoice",
                    subject_template="Your invoice",
                    body_template="Thank you.",
                    template_type="invoice",
                )
            )
            db.add(Customer(name="Birchwood Dental"))
            db.add(Vendor(name="Harbor Office Supply"))
            for key, value in {
                "company_name": "Firm Standard",
                "company_address1": "1 Template Way",
                "company_tax_id": "00-0000000",
                "company_phone": "555-0100",
                "company_email": "books@firm.example",
                "display_name": "Firm Standard DBA",
                "default_terms": "Net 21",
                "invoice_prefix": "INV-",
                "invoice_next_number": "4321",
                "estimate_next_number": "777",
                "invoice_notes": "Thank you for choosing us.",
                "report_basis": "cash",
                "feature_budgets": "false",
                "fiscal_year_start_month": "7",
                "closing_date": "2026-12-31",
                "smtp_host": "mail.firm.example",
                "smtp_user": "books@firm.example",
                "smtp_password": made_up.password(),
                "stripe_secret_key": made_up.stripe_key(),
                "stripe_enabled": "true",
                "simplefin_access_url": "https://bridge.example/" + made_up.password(),
                "ai_api_key": made_up.password(),
                "ai_provider": "example",
                "mercury_api_token": made_up.password(),
                "closing_date_password": made_up.password(),
                "developer_sandbox": "1",
                "statements_pack_firm_name": "Example Firm CPAs",
                "default_deposit_account_id": str(fees.id),
            }.items():
                set_setting(db, key, value)
            if users:
                set_password(db, users[0][1])
                for username, password, role in users:
                    _add_user(db, username, password, role)
            db.commit()
            return {"fees_id": fees.id, "sub_id": sub.id}
    finally:
        engine.dispose()


@pytest.fixture
def install(tmp_path, monkeypatch):
    """An install with a template company made the normal way and dressed,
    started for it. ``install.serve(...)`` turns it into a Server Edition
    host with a second company."""
    data = tmp_path
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(data))
    made = company_service.manifest_create_company("Firm Standard")
    assert made["success"], made
    template = made["file"]
    url = "sqlite:///" + (data / "companies" / template).as_posix()
    for module in ("app.database", "app.services.served_companies"):
        monkeypatch.setattr(f"{module}.DATABASE_URL", url)
    from app.services import backup_service

    monkeypatch.setattr(company_service, "DATABASE_URL", url)
    monkeypatch.setattr(backup_service, "DATABASE_URL", url)
    monkeypatch.setattr(backup_service, "BACKUP_DIR", data / "backups")
    (data / "backups").mkdir()

    from app.services.audit import register_audit_hooks

    engine = db_module.create_engine(url)
    db_module.enable_sqlite_tuning(engine)
    factory = sessionmaker(
        class_=CompanySession, autocommit=False, autoflush=False, bind=engine
    )
    register_audit_hooks(factory)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    app.dependency_overrides.clear()
    auth_service.forget_company_ids()

    class Install:
        pass

    box = Install()
    box.data = data
    box.template = template
    box.password = made_up.password()
    box.other_password = made_up.password()
    box.ids = _dress_template(
        data,
        template,
        [("pat", box.password, "admin"), ("lee", box.password, "bookkeeper")],
    )

    def serve(name, users):
        """A second company, with these users, and the host serving both."""
        other = company_service.manifest_create_company(name)
        assert other["success"], other
        _dress_template(data, other["file"], users)
        other_engine = _open(data, other["file"])
        with Session(other_engine) as db:
            settings_service.set_setting(db, "company_name", name)
            db.commit()
        other_engine.dispose()
        monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1")
        served_companies._manifest_cache.update(stamp=None, rows=[])
        return other["file"]

    box.serve = serve

    def sign_in(username, password, company=None):
        client = TestClient(app)
        if company:
            r = client.post("/api/auth/company", json={"file": company})
            assert r.status_code == 200, r.text
        r = client.post(
            "/api/auth/login", json={"username": username, "password": password}
        )
        assert r.status_code == 200, r.text
        return client

    box.sign_in = sign_in
    try:
        yield box
    finally:
        db_module.forget_company_engines()
        engine.dispose()
        auth_service.forget_company_ids()
        served_companies._manifest_cache.update(stamp=None, rows=[])


def _make(client, **body):
    return client.post("/api/companies", json=body)


def test_a_new_company_of_every_type_holds_only_what_is_replaced_or_kept(install):
    """What a new company starts with is either replaced from the template
    or is its own settings: nothing else is there to be left pointing at an
    account that was replaced."""
    allowed = set(ct.COPIED_TABLES) | set(ct.KEPT_FROM_NEW_COMPANY)
    for kind in ("business", "nonprofit", "construction", "real_estate"):
        made = company_service.manifest_create_company(
            f"Starter {kind}", company_type=kind
        )
        assert made["success"], made
        tables = [
            r[0]
            for r in _rows(
                install.data,
                made["file"],
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'",
            )
        ]
        holding = {
            t
            for t in tables
            if _rows(install.data, made["file"], f'SELECT COUNT(*) FROM "{t}"')[0][0]
        }
        assert holding <= allowed, (kind, sorted(holding - allowed))


def test_the_new_company_gets_the_templates_setup(install):
    client = install.sign_in("pat", install.password)
    r = _make(client, name="Juniper Row Bakery", template=install.template)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["template"] == {"name": "Firm Standard", "file": install.template}
    new = made["file"]
    data = install.data

    def chart(filename):
        return _rows(
            data,
            filename,
            "SELECT id, account_number, name, account_type, parent_id, is_active, "
            "is_system, detail_type FROM accounts ORDER BY id",
        )

    assert chart(new) == chart(install.template)
    numbers = {r[1]: r for r in chart(new)}
    assert numbers["4111"][4] == install.ids["fees_id"]  # the sub-account's parent
    assert not numbers["4190"][5]  # an inactive account stays inactive
    # every balance is zero
    assert _rows(data, new, "SELECT COUNT(*) FROM accounts WHERE balance != 0") == [
        (0,)
    ]
    assert _rows(
        data, install.template, "SELECT COUNT(*) FROM accounts WHERE balance != 0"
    ) == [(1,)]

    item = _rows(
        data,
        new,
        "SELECT name, code, rate, income_account_id, quantity_on_hand, avg_cost, "
        "stripe_product_id FROM items",
    )
    assert len(item) == 1
    name, code, rate, income, on_hand, avg_cost, product = item[0]
    assert (name, code, income) == (
        "Monthly Bookkeeping",
        "BK-M",
        install.ids["fees_id"],
    )
    assert Decimal(str(rate)) == Decimal("450")
    assert Decimal(str(on_hand)) == 0 and Decimal(str(avg_cost)) == 0
    assert product is None

    classes = dict(_rows(data, new, "SELECT name, donor_name FROM classes"))
    assert classes["Tax Season"] is None
    assert ("Net 21",) in _rows(data, new, "SELECT name FROM payment_terms")
    assert _rows(data, new, "SELECT name FROM email_templates") == [("Firm invoice",)]

    # settings that say how the firm works
    assert _setting(data, new, "default_terms") == "Net 21"
    assert _setting(data, new, "invoice_prefix") == "INV-"
    assert _setting(data, new, "invoice_notes") == "Thank you for choosing us."
    assert _setting(data, new, "report_basis") == "cash"
    assert _setting(data, new, "feature_budgets") == "false"
    assert _setting(data, new, "fiscal_year_start_month") == "7"
    assert _setting(data, new, "statements_pack_firm_name") == "Example Firm CPAs"
    assert _setting(data, new, "default_deposit_account_id") == str(
        install.ids["fees_id"]
    )


def test_nothing_entered_and_no_secret_or_identity_comes_along(install):
    client = install.sign_in("pat", install.password)
    r = _make(client, name="Juniper Row Bakery", template=install.template)
    assert r.status_code == 201, r.text
    new = r.json()["file"]
    data = install.data

    # the identity is what was typed
    assert _setting(data, new, "company_name") == "Juniper Row Bakery"
    for key in (
        "company_address1",
        "company_tax_id",
        "company_phone",
        "company_email",
        "display_name",
        # the counters start fresh, and the closing date is the company's own
        "invoice_next_number",
        "estimate_next_number",
        "closing_date",
        "closing_date_password",
        # no secret, no connection
        "smtp_host",
        "smtp_user",
        "smtp_password",
        "stripe_secret_key",
        "stripe_enabled",
        "simplefin_access_url",
        "ai_api_key",
        "ai_provider",
        "mercury_api_token",
        "developer_sandbox",
        "auth_password_hash",
        "session_secret",
    ):
        assert _setting(data, new, key) is None, key

    # every setting the new company holds was put there by the normal
    # creation or is on the copy list
    kept = {"company_name", "backup_at_close"}
    for (key,) in _rows(data, new, "SELECT key FROM settings"):
        assert key in kept or ct.setting_is_copied(key), key

    # a table that is not copied holds what a company made the normal way
    # holds, and the one audit line
    plain = company_service.manifest_create_company("Plain Starter")["file"]
    tables = [
        r[0]
        for r in _rows(
            data,
            new,
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%'",
        )
    ]
    for table in tables:
        if table in ct.COPIED_TABLES or table in ct.KEPT_FROM_NEW_COMPANY:
            continue
        count = _rows(data, new, f'SELECT COUNT(*) FROM "{table}"')[0][0]
        normal = _rows(data, plain, f'SELECT COUNT(*) FROM "{table}"')[0][0]
        assert count == normal + (1 if table == "audit_log" else 0), table
    assert _rows(data, new, "SELECT COUNT(*) FROM customers") == [(0,)]
    assert _rows(data, new, "SELECT COUNT(*) FROM vendors") == [(0,)]
    assert _rows(data, new, "SELECT COUNT(*) FROM api_tokens") == [(0,)]

    # and the template is as it was
    assert _setting(data, install.template, "invoice_next_number") == "4321"
    assert _rows(data, install.template, "SELECT COUNT(*) FROM customers") == [(1,)]


def test_the_new_companys_audit_log_names_the_template(install):
    client = install.sign_in("pat", install.password)
    new = _make(client, name="Juniper Row Bakery", template=install.template).json()[
        "file"
    ]
    rows = _rows(
        install.data,
        new,
        "SELECT table_name, action, new_values, username FROM audit_log",
    )
    assert len(rows) == 1
    table, action, values, username = rows[0]
    values = json.loads(values) if isinstance(values, str) else values
    assert (table, action, username) == ("company", "INSERT", "pat")
    assert values["started_from"] == "Firm Standard"
    assert values["template_file"] == install.template
    assert "accounts" in values["copied"]


def test_a_first_month_and_entity_typed_for_the_company_are_saved(install):
    client = install.sign_in("pat", install.password)
    r = _make(
        client,
        name="Alder Street Toys",
        template=install.template,
        fiscal_year_start_month=10,
        entity_type="s_corp",
    )
    assert r.status_code == 201, r.text
    new = r.json()["file"]
    assert _setting(install.data, new, "fiscal_year_start_month") == "10"
    assert _setting(install.data, new, "entity_type") == "s_corp"
    # without a template, too
    r = _make(client, name="Alder Street Books", fiscal_year_start_month=4)
    assert r.status_code == 201, r.text
    assert _setting(install.data, r.json()["file"], "fiscal_year_start_month") == "4"
    assert "template" not in r.json()


@pytest.mark.parametrize(
    "body, sentence",
    [
        ({"fiscal_year_start_month": 13}, ct.MONTH_REFUSAL),
        ({"entity_type": "banana"}, "entity_type must be one of"),
        ({"template": "no-such-company.db"}, ct.TEMPLATE_UNKNOWN),
    ],
)
def test_a_refused_request_makes_no_company(install, body, sentence):
    client = install.sign_in("pat", install.password)
    before = sorted(p.name for p in (install.data / "companies").iterdir())
    r = _make(client, name="Alder Street Toys", **body)
    assert r.status_code == 400, r.text
    assert sentence in r.json()["detail"]
    assert sorted(p.name for p in (install.data / "companies").iterdir()) == before


def test_a_type_other_than_the_templates_is_refused(install):
    client = install.sign_in("pat", install.password)
    r = _make(
        client,
        name="Alder Street Toys",
        template=install.template,
        company_type="construction",
    )
    assert r.status_code == 400, r.text
    assert "Business company, as the template is" in r.json()["detail"]
    r = _make(
        client,
        name="Alder Street Toys",
        template=install.template,
        company_type="business",
    )
    assert r.status_code == 201, r.text


def test_a_copy_that_fails_leaves_no_company_behind(install, monkeypatch):
    client = install.sign_in("pat", install.password)

    def boom(session, snap):
        raise RuntimeError("the disk is full")

    monkeypatch.setattr(ct, "apply_snapshot", boom)
    r = _make(client, name="Alder Street Toys", template=install.template)
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == ct.COPY_FAILED
    assert not list((install.data / "companies").glob("alder-street-toys.db*"))
    manifest = json.loads((install.data / "companies.json").read_text())
    assert [c["file"] for c in manifest["companies"]] == [install.template]
    # and the name is free again
    monkeypatch.undo()


def test_a_construction_template_keeps_its_cost_codes_pointing_at_its_chart(install):
    made = company_service.manifest_create_company(
        "Firm Standard Builders", company_type="construction"
    )
    assert made["success"], made
    snap_engine = _open(install.data, made["file"])
    try:
        with Session(snap_engine) as db:
            snap = ct.read_template(
                db, name="Firm Standard Builders", file=made["file"]
            )
    finally:
        snap_engine.dispose()
    assert snap.company_type == "construction"
    engine = db_module.create_engine(
        "sqlite:///" + (install.data / "companies" / install.template).as_posix()
    )
    try:
        with Session(engine) as db:
            result = ct.make_company(db, "Lantern Hill Builders", template=snap)
    finally:
        engine.dispose()
    assert result["success"], result
    new = result["file"]
    assert _setting(install.data, new, "company_type") == "construction"
    for table in ("accounts", "cost_codes", "cost_types", "trade_packages"):
        sql = f'SELECT * FROM "{table}" ORDER BY 1'
        mine = [r[:-2] for r in _rows(install.data, new, sql)]
        theirs = [r[:-2] for r in _rows(install.data, made["file"], sql)]
        assert len(mine) == len(theirs) and len(mine) > 0, table
    # the accounts the app remembers by id are the template's
    remembered = "SELECT key, value FROM settings WHERE key LIKE 'system_account_%'"
    assert sorted(_rows(install.data, new, remembered)) == sorted(
        _rows(install.data, made["file"], remembered)
    )
    dangling = _rows(
        install.data,
        new,
        "SELECT COUNT(*) FROM cost_types WHERE default_account_id IS NOT NULL "
        "AND default_account_id NOT IN (SELECT id FROM accounts)",
    )
    assert dangling == [(0,)]


# ---------------------------------------------------------------------------
# Who may use a company as a template
# ---------------------------------------------------------------------------


def test_the_company_in_hand_is_offered_to_its_administrator(install):
    client = install.sign_in("pat", install.password)
    offered = client.get("/api/companies/templates").json()
    assert [(c["file"], c["current"], c["company_type"]) for c in offered] == [
        (install.template, True, "business")
    ]


def test_a_bookkeeper_is_offered_none_and_makes_none(install):
    client = install.sign_in("lee", install.password)
    assert client.get("/api/companies/templates").status_code == 403
    r = _make(client, name="Alder Street Toys", template=install.template)
    assert r.status_code == 403, r.text
    assert not list((install.data / "companies").glob("alder-street-toys.db*"))


def test_another_company_is_a_template_only_for_its_administrator(install):
    # pat is an administrator of both, with one password; kim is an
    # administrator here and a bookkeeper there
    other = install.serve(
        "Second Standard",
        [
            ("pat", install.password, "admin"),
            ("kim", install.password, "bookkeeper"),
        ],
    )
    engine = _open(install.data, install.template)
    with Session(engine) as db:
        _add_user(db, "kim", install.password, "admin")
        db.commit()
    engine.dispose()

    pat = install.sign_in("pat", install.password)
    offered = {c["file"] for c in pat.get("/api/companies/templates").json()}
    assert offered == {install.template, other}
    r = _make(pat, name="Alder Street Toys", template=other)
    assert r.status_code == 201, r.text
    assert r.json()["template"]["name"] == "Second Standard"
    assert ("Net 21",) in _rows(
        install.data, r.json()["file"], "SELECT name FROM payment_terms"
    )

    kim = install.sign_in("kim", install.password)
    offered = {c["file"] for c in kim.get("/api/companies/templates").json()}
    assert offered == {install.template}
    r = _make(kim, name="Alder Street Books", template=other)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == ct.TEMPLATE_NOT_YOURS
    assert not list((install.data / "companies").glob("alder-street-books.db*"))


def test_a_company_with_another_password_is_not_a_template(install):
    other = install.serve("Second Standard", [("pat", install.other_password, "admin")])
    pat = install.sign_in("pat", install.password)
    offered = {c["file"] for c in pat.get("/api/companies/templates").json()}
    assert offered == {install.template}
    r = _make(pat, name="Alder Street Toys", template=other)
    assert r.status_code == 403, r.text


def test_a_password_changed_there_since_ends_the_use(install):
    other = install.serve("Second Standard", [("pat", install.password, "admin")])
    pat = install.sign_in("pat", install.password)
    assert other in {c["file"] for c in pat.get("/api/companies/templates").json()}

    from app.models.users import User
    from app.services.auth import hash_password

    engine = _open(install.data, other)
    with Session(engine) as db:
        user = db.query(User).filter(User.username == "pat").one()
        user.password_hash = hash_password(made_up.password())
        db.commit()
    engine.dispose()
    r = _make(pat, name="Alder Street Toys", template=other)
    assert r.status_code == 403, r.text
    assert not list((install.data / "companies").glob("alder-street-toys.db*"))


def test_an_api_token_is_offered_no_template():
    from types import SimpleNamespace

    from app.routes.companies import _usable_templates

    request = SimpleNamespace(
        state=SimpleNamespace(token_principal={"role": "bookkeeper"})
    )
    assert _usable_templates(request, None) == []


def test_a_server_that_keeps_databases_refuses_in_one_sentence(install, monkeypatch):
    client = install.sign_in("pat", install.password)
    monkeypatch.setattr(company_service, "_is_sqlite", lambda: False)
    r = _make(client, name="Alder Street Toys", template=install.template)
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == ct.NOT_ON_DATABASES
    out = ct.make_company(None, "Alder Street Toys", fiscal_year_start_month=3)
    assert out == {"success": False, "error": ct.NOT_ON_DATABASES}
    assert client.get("/api/companies/templates").json() == []


# ---------------------------------------------------------------------------
# The form
# ---------------------------------------------------------------------------


def test_the_new_company_form_offers_start_from():
    src = (ROOT / "app" / "static" / "js" / "companies.js").read_text(encoding="utf-8")
    form = src.split("showCreate(", 1)[1].split("async create(", 1)[0]
    assert 'name="template"' in form
    assert "Start from" in form
    assert "/companies/templates" in form
