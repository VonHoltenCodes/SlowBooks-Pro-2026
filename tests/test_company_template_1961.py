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
    """Three lists: copied, copied only when chosen, never copied. A table
    is on exactly one."""
    tables = set(_tables())
    copied = set(ct.COPIED_TABLES)
    chosen = set(ct.CHOSEN_TABLES)
    never = set(ct.NEVER_COPIED_TABLES) | set(ct.KEPT_FROM_NEW_COMPANY)
    undecided = tables - copied - chosen - never
    assert not undecided, (
        "New table(s) with no decision: put each in COPIED_TABLES, "
        "CHOSEN_TABLES or NEVER_COPIED_TABLES in "
        f"app/services/company_template.py: {sorted(undecided)}"
    )
    assert not copied & never
    assert not copied & chosen
    assert not chosen & never
    # a list that names a table the schema no longer has is out of date
    assert not (copied | chosen | set(ct.NEVER_COPIED_TABLES)) - tables


def test_what_comes_only_when_chosen_is_these_three_tables():
    assert set(ct.CHOSEN_TABLES) == {
        "bank_rules",
        "memorized_transactions",
        "memorized_transaction_lines",
    }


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


def test_every_column_of_a_chosen_table_is_copied_given_or_left_fresh():
    for name, spec in ct.CHOSEN_TABLES.items():
        columns = {c.name for c in _tables()[name].columns}
        parts = (set(spec.columns), set(spec.given), set(spec.fresh))
        listed = set().union(*parts)
        assert columns - listed == set(), (
            f"{name} has new column(s) with no decision: put each in the "
            "table's columns (copied), given (set on every row) or fresh "
            f"(not copied): {sorted(columns - listed)}"
        )
        assert listed - columns == set(), (name, sorted(listed - columns))
        assert sum(len(part) for part in parts) == len(listed), name


def test_a_copied_link_points_only_into_a_copied_table():
    """Rows keep their ids, so a copied column that names another row must
    name one that was copied with it."""
    for name, spec in ct.COPIED_TABLES.items():
        table = _tables()[name]
        for column in spec.columns:
            for fk in table.c[column].foreign_keys:
                assert fk.column.table.name in ct.COPIED_TABLES, (name, column)
    # a chosen table's links: into the copied tables or its own header
    for name, spec in ct.CHOSEN_TABLES.items():
        table = _tables()[name]
        for column in spec.columns:
            for fk in table.c[column].foreign_keys:
                target = fk.column.table.name
                assert target in ct.COPIED_TABLES or target in ct.CHOSEN_TABLES, (
                    name,
                    column,
                )


def test_no_vendor_customer_or_job_is_ever_read_from_a_chosen_table():
    from app.models.memorized import MODE_REMIND

    for name, spec in ct.CHOSEN_TABLES.items():
        for column in ("vendor_id", "customer_id", "job_id"):
            if column in _tables()[name].c:
                assert column in spec.fresh, (name, column)
    memorized = ct.CHOSEN_TABLES["memorized_transactions"]
    assert memorized.given == {
        "mode": MODE_REMIND,
        "is_active": False,
        "entered_count": 0,
    }
    assert {"last_entered_on", "last_document_id"} <= set(memorized.fresh)
    # a rule's cost code and type mean something only with its job
    assert {"cost_code_id", "cost_type"} <= set(ct.CHOSEN_TABLES["bank_rules"].fresh)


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
                    # the company's own fields on an item (#2015)
                    custom1="A-14-3",
                    custom4="Top shelf",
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
                # an item's custom fields and where they print (#2015)
                "item_custom1_name": "Bin",
                "item_custom1_print_po": "true",
                "item_code_print_bill": "true",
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
    # the item's custom fields come with it (#2015), and so do their names
    # and the choice of where each prints
    assert _rows(
        data, new, "SELECT custom1, custom2, custom3, custom4, custom5 FROM items"
    ) == [("A-14-3", None, None, "Top shelf", None)]
    assert _setting(data, new, "item_custom1_name") == "Bin"
    assert _setting(data, new, "item_custom1_print_po") == "true"
    assert _setting(data, new, "item_code_print_bill") == "true"
    assert _setting(data, new, "item_custom1_print_bill") in (None, "false")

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


def test_the_new_companys_audit_log_does_not_name_the_other_company(install):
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
    # that it was started from another company, and the counts: the other
    # company is a different client's, and is not named in this one's log
    assert values["started_from"] == "another company"
    assert "template_file" not in values
    assert "accounts" in values["copied"] and values["settings_copied"] > 0
    assert "Firm Standard" not in str(rows) and install.template not in str(rows)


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
# Bank rules and memorized transactions, each by the person's choice
# ---------------------------------------------------------------------------


def _add_extras(data, filename, ids):
    """Bank rules and memorized transactions in the template: ones that
    come, and ones that must be left out."""
    from datetime import date

    from app.models.accounts import Account
    from app.models.bank_rules import BankRule
    from app.models.classes import TxnClass
    from app.models.contacts import Customer, Vendor
    from app.models.memorized import (
        KIND_BILL,
        KIND_JOURNAL,
        MODE_AUTO,
        MemorizedTransaction,
        MemorizedTransactionLine,
    )

    engine = _open(data, filename)
    try:
        with Session(engine) as db:
            vendor = db.query(Vendor).first()
            customer = db.query(Customer).first()
            season = db.query(TxnClass).filter(TxnClass.name == "Tax Season").one()
            receivable = (
                db.query(Account).filter(Account.account_number == "1100").one()
            )
            fees, sub = ids["fees_id"], ids["sub_id"]
            job = 41  # a job of the template's; none is in the new company
            db.add_all(
                [
                    # keeps its account; loses its vendor, job and cost code
                    BankRule(
                        name="Office supplies",
                        pattern="HARBOR OFFICE",
                        rule_type="starts_with",
                        account_id=fees,
                        vendor_id=vendor.id,
                        job_id=job,
                        cost_code_id=7,
                        cost_type="material",
                        amount_min=Decimal("10.00"),
                        amount_max=Decimal("500.00"),
                        amount_direction="out",
                        priority=5,
                    ),
                    # these three do nothing without what stays behind
                    BankRule(name="Vendor only", pattern="HARBOR", vendor_id=vendor.id),
                    BankRule(
                        name="Customer only",
                        pattern="BIRCHWOOD",
                        customer_id=customer.id,
                        job_id=job,
                    ),
                    BankRule(
                        name="Job costs only",
                        pattern="LUMBER",
                        job_id=job,
                        cost_code_id=7,
                        cost_type="material",
                    ),
                    BankRule(name="Memo only", pattern="SERVICE FEE", memo="Bank fee"),
                    BankRule(
                        name="Class only",
                        pattern="SEASONAL",
                        class_id=season.id,
                        is_active=False,
                    ),
                    BankRule(
                        name="By the description",
                        pattern="",
                        description_pattern="METER 5512",
                        description_rule_type="contains",
                        description_join="and",
                        account_id=sub,
                    ),
                    # found only by its vendor's name: matches nothing now
                    BankRule(
                        name="Star",
                        pattern="*",
                        account_id=fees,
                        vendor_id=vendor.id,
                    ),
                    # its account is no longer on the chart
                    BankRule(name="Gone", pattern="GONE", account_id=987654),
                ]
            )
            accrual = MemorizedTransaction(
                kind=KIND_JOURNAL,
                name="Month-end accrual",
                mode=MODE_AUTO,
                frequency="monthly",
                interval=1,
                start_date=date(2025, 1, 31),
                next_date=date(2025, 4, 30),
                anchor_day=31,
                occurrences_limit=None,
                entered_count=3,
                is_active=True,
                last_entered_on=date(2025, 3, 31),
                last_document_id=812,
                description="Accrue the month",
                reference="ACC",
                class_id=season.id,
                job_id=job,
            )
            accrual.lines = [
                MemorizedTransactionLine(
                    line_order=0,
                    account_id=fees,
                    description="Accrual",
                    debit=Decimal("250.00"),
                    job_id=job,
                    is_billable=True,
                    class_id=season.id,
                ),
                MemorizedTransactionLine(
                    line_order=1, account_id=sub, credit=Decimal("250.00")
                ),
            ]
            rent = MemorizedTransaction(
                kind=KIND_BILL,
                name="Office rent",
                mode=MODE_AUTO,
                frequency="monthly",
                interval=1,
                start_date=date(2025, 1, 1),
                next_date=date(2025, 4, 1),
                anchor_day=1,
                vendor_id=vendor.id,
                bill_number="RENT",
            )
            rent.lines = [
                MemorizedTransactionLine(
                    line_order=0,
                    account_id=fees,
                    quantity=Decimal("1"),
                    rate=Decimal("900.00"),
                )
            ]
            # saved before a journal line on Accounts Receivable was refused
            old = MemorizedTransaction(
                kind=KIND_JOURNAL,
                name="Old receivable entry",
                frequency="monthly",
                interval=1,
                start_date=date(2025, 1, 1),
                next_date=date(2025, 4, 1),
                anchor_day=1,
            )
            old.lines = [
                MemorizedTransactionLine(
                    line_order=0, account_id=receivable.id, debit=Decimal("5.00")
                ),
                MemorizedTransactionLine(
                    line_order=1, account_id=fees, credit=Decimal("5.00")
                ),
            ]
            db.add_all([accrual, rent, old])
            db.commit()
            return {"class_id": season.id, "accrual_id": accrual.id}
    finally:
        engine.dispose()


ALL_RULES_SENTENCE = (
    "4 bank rules (5 left out: without a vendor, customer or job they would "
    "do nothing)."
)
MEMORIZED_SENTENCE = (
    "1 memorized journal entry, paused (1 memorized bill left out: a bill "
    "names a vendor; 1 journal entry left out: a line is on Accounts "
    "Receivable, Accounts Payable or an account that is gone)."
)


def _nothing_posted(data, filename):
    for table in (
        "transactions",
        "transaction_lines",
        "bills",
        "bill_lines",
        "vendors",
        "customers",
        "jobs",
        "bank_transactions",
    ):
        assert _rows(data, filename, f'SELECT COUNT(*) FROM "{table}"') == [(0,)], table
    assert _rows(
        data, filename, "SELECT COUNT(*) FROM accounts WHERE balance != 0"
    ) == [(0,)]


def test_neither_comes_unless_chosen(install):
    _add_extras(install.data, install.template, install.ids)
    client = install.sign_in("pat", install.password)
    r = _make(client, name="Juniper Row Bakery", template=install.template)
    assert r.status_code == 201, r.text
    made = r.json()
    assert "summary" not in made and "came_with" not in made
    for table in ct.CHOSEN_TABLES:
        assert _rows(install.data, made["file"], f'SELECT COUNT(*) FROM "{table}"') == [
            (0,)
        ], table
    # false is the same as left out
    r = _make(
        client,
        name="Alder Street Toys",
        template=install.template,
        copy_bank_rules=False,
        copy_memorized_transactions=False,
    )
    assert r.status_code == 201, r.text
    assert "summary" not in r.json()
    assert _rows(install.data, r.json()["file"], "SELECT COUNT(*) FROM bank_rules") == [
        (0,)
    ]


def test_bank_rules_come_without_their_vendor_customer_and_job(install):
    extras = _add_extras(install.data, install.template, install.ids)
    client = install.sign_in("pat", install.password)
    r = _make(
        client,
        name="Juniper Row Bakery",
        template=install.template,
        copy_bank_rules=True,
    )
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["came_with"] == {"bank_rules": {"copied": 4, "left_out": 5}}
    assert made["summary"] == ALL_RULES_SENTENCE
    new = made["file"]
    rules = {
        row[0]: row[1:]
        for row in _rows(
            install.data,
            new,
            "SELECT name, pattern, rule_type, account_id, class_id, memo, priority, "
            "is_active, amount_min, amount_max, amount_direction, "
            "description_pattern, description_rule_type, description_join "
            "FROM bank_rules",
        )
    }
    assert sorted(rules) == [
        "By the description",
        "Class only",
        "Memo only",
        "Office supplies",
    ]
    # a rule with a vendor keeps its account, its pattern and its amounts
    supplies = rules["Office supplies"]
    assert supplies[:7] == (
        "HARBOR OFFICE",
        "starts_with",
        install.ids["fees_id"],
        None,
        None,
        5,
        1,
    )
    assert (Decimal(str(supplies[7])), Decimal(str(supplies[8])), supplies[9]) == (
        Decimal("10"),
        Decimal("500"),
        "out",
    )
    assert rules["Memo only"][4] == "Bank fee"
    # an inactive rule stays inactive
    assert rules["Class only"][3] == extras["class_id"] and not rules["Class only"][6]
    assert rules["By the description"][10:] == ("METER 5512", "contains", "and")
    assert rules["By the description"][2] == install.ids["sub_id"]
    # no vendor, customer or job on any rule, and no cost code without a job
    assert _rows(
        install.data,
        new,
        "SELECT COUNT(*) FROM bank_rules WHERE vendor_id IS NOT NULL "
        "OR customer_id IS NOT NULL OR job_id IS NOT NULL "
        "OR cost_code_id IS NOT NULL OR cost_type IS NOT NULL",
    ) == [(0,)]
    # every rule that came is one the rule form would save
    from app.services.bank_rules_engine import rule_problem

    for name, rule in rules.items():
        assert rule_problem(rule[0], rule[12], rule[10]) is None, name
    # memorized transactions were not asked for
    assert _rows(install.data, new, "SELECT COUNT(*) FROM memorized_transactions") == [
        (0,)
    ]
    _nothing_posted(install.data, new)
    # the template keeps every rule, as it was
    assert _rows(install.data, install.template, "SELECT COUNT(*) FROM bank_rules") == [
        (9,)
    ]
    assert _rows(
        install.data,
        install.template,
        "SELECT COUNT(*) FROM bank_rules WHERE vendor_id IS NOT NULL",
    ) == [(3,)]


def test_a_memorized_journal_entry_arrives_paused_and_a_bill_is_left_out(install):
    from datetime import date, timedelta

    from app.models.memorized import MODE_REMIND

    extras = _add_extras(install.data, install.template, install.ids)
    client = install.sign_in("pat", install.password)
    before = date.today()
    r = _make(
        client,
        name="Juniper Row Bakery",
        template=install.template,
        copy_memorized_transactions=True,
    )
    after = date.today()
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["came_with"] == {
        "memorized": {"copied": 1, "left_out_bills": 1, "left_out_journal": 1}
    }
    assert made["summary"] == MEMORIZED_SENTENCE
    new = made["file"]
    rows = _rows(
        install.data,
        new,
        "SELECT id, kind, name, mode, is_active, entered_count, last_entered_on, "
        "last_document_id, job_id, vendor_id, next_date, frequency, interval, "
        "anchor_day, start_date, class_id, description, reference "
        "FROM memorized_transactions",
    )
    assert len(rows) == 1
    row = rows[0]
    assert row[:3] == (extras["accrual_id"], "journal", "Month-end accrual")
    # paused, remind only, nothing entered, no job
    assert row[3] == MODE_REMIND
    assert not row[4]
    assert row[5] == 0
    assert row[6:10] == (None, None, None, None)
    # the next date is not in the past: the first month end from today
    next_date = date.fromisoformat(str(row[10])[:10])
    assert next_date >= before
    assert next_date <= after + timedelta(days=31)
    assert (next_date + timedelta(days=1)).day == 1  # a schedule held to the 31st
    assert row[11:14] == ("monthly", 1, 31)
    assert str(row[14])[:10] == "2025-01-31"
    assert row[15:] == (extras["class_id"], "Accrue the month", "ACC")

    lines = _rows(
        install.data,
        new,
        "SELECT memorized_id, line_order, account_id, debit, credit, job_id, "
        "is_billable, class_id, item_id, description "
        "FROM memorized_transaction_lines ORDER BY line_order",
    )
    assert [(ln[0], ln[1], ln[2]) for ln in lines] == [
        (extras["accrual_id"], 0, install.ids["fees_id"]),
        (extras["accrual_id"], 1, install.ids["sub_id"]),
    ]
    assert Decimal(str(lines[0][3])) == Decimal("250") and lines[0][4] is None
    assert Decimal(str(lines[1][4])) == Decimal("250") and lines[1][3] is None
    assert [(ln[5], bool(ln[6]), ln[8]) for ln in lines] == [(None, False, None)] * 2
    assert lines[0][7] == extras["class_id"] and lines[0][9] == "Accrual"

    # nothing is entered by the copy, and nothing is due to be
    _nothing_posted(install.data, new)
    assert _rows(install.data, new, "SELECT COUNT(*) FROM bank_rules") == [(0,)]
    # the template's own schedule is as it was
    assert _rows(
        install.data,
        install.template,
        "SELECT mode, is_active, entered_count, last_document_id "
        f"FROM memorized_transactions WHERE id = {extras['accrual_id']}",
    ) == [("auto", 1, 3, 812)]


def test_what_arrives_paused_enters_nothing_when_the_scheduler_runs(install):
    """The new company's own run of due memorized transactions finds none:
    what came is paused and set to remind."""
    from datetime import date, timedelta

    from app.services.memorized_service import enter_due_memorized, schedule_rows

    _add_extras(install.data, install.template, install.ids)
    client = install.sign_in("pat", install.password)
    new = _make(
        client,
        name="Juniper Row Bakery",
        template=install.template,
        copy_memorized_transactions=True,
    ).json()["file"]
    engine = _open(install.data, new)
    try:
        with Session(engine) as db:
            far = date.today() + timedelta(days=400)
            assert enter_due_memorized(db, as_of=far) == []
            listed = schedule_rows(db, as_of=far)
            assert [(r["name"], r["status"], r["is_due"]) for r in listed] == [
                ("Month-end accrual", "paused", False)
            ]
    finally:
        engine.dispose()
    _nothing_posted(install.data, new)


def test_the_next_date_is_moved_the_way_resuming_moves_it():
    """apply_chosen uses the memorized service's own roll forward: a date
    already ahead is left alone, a past one lands on the schedule's next
    occurrence on or after the day the company is made."""
    from datetime import date

    from app.services.recurring_service import roll_next_due_forward

    today = date(2027, 2, 10)
    for frequency, interval, anchor, current in (
        ("monthly", 1, 31, date(2025, 4, 30)),
        ("weekly", 2, 5, date(2026, 12, 4)),
        ("yearly", 1, 15, date(2024, 6, 15)),
        ("monthly", 1, 1, date(2027, 6, 1)),
    ):
        rolled = roll_next_due_forward(current, frequency, today, interval, anchor)
        assert rolled >= today
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        try:
            with Session(engine) as db:
                snap = ct.Snapshot(name="T", file="t.db", company_type="business")
                snap.chosen[ct.MEMORIZED] = [
                    {
                        "id": 1,
                        "kind": "journal",
                        "name": "Entry",
                        "frequency": frequency,
                        "interval": interval,
                        "start_date": current,
                        "next_date": current,
                        "anchor_day": anchor,
                        "end_date": None,
                        "occurrences_limit": None,
                        "description": None,
                        "reference": None,
                        "is_adjusting": False,
                        "basis": None,
                        "class_id": None,
                    }
                ]
                snap.chosen[ct.MEMORIZED_LINES] = []
                came = ct.apply_chosen(db, snap, today)
                assert came == {
                    "memorized": {
                        "copied": 1,
                        "left_out_bills": 0,
                        "left_out_journal": 0,
                    }
                }
                from app.models.memorized import MemorizedTransaction

                mem = db.query(MemorizedTransaction).one()
                assert mem.next_date == rolled, frequency
                assert mem.is_active is False and mem.mode == "remind"
                assert mem.entered_count == 0
        finally:
            engine.dispose()


def test_both_chosen_and_the_audit_log_carries_the_counts(install):
    _add_extras(install.data, install.template, install.ids)
    client = install.sign_in("pat", install.password)
    r = _make(
        client,
        name="Juniper Row Bakery",
        template=install.template,
        copy_bank_rules=True,
        copy_memorized_transactions=True,
    )
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["summary"] == ALL_RULES_SENTENCE + " " + MEMORIZED_SENTENCE
    rows = _rows(install.data, made["file"], "SELECT new_values FROM audit_log")
    assert len(rows) == 1
    values = json.loads(rows[0][0]) if isinstance(rows[0][0], str) else rows[0][0]
    assert values["started_from"] == "another company"
    assert (values["bank_rules_copied"], values["bank_rules_left_out"]) == (4, 5)
    assert values["memorized_journal_entries_copied"] == 1
    assert values["memorized_bills_left_out"] == 1
    assert values["memorized_journal_entries_left_out"] == 1
    # a company that chose neither says nothing of them
    plain = _make(client, name="Alder Street Toys", template=install.template).json()
    plain_rows = _rows(install.data, plain["file"], "SELECT new_values FROM audit_log")
    plain_values = (
        json.loads(plain_rows[0][0])
        if isinstance(plain_rows[0][0], str)
        else plain_rows[0][0]
    )
    assert not [k for k in plain_values if "bank_rules" in k or "memorized" in k]


def test_a_template_with_none_says_so(install):
    client = install.sign_in("pat", install.password)
    r = _make(
        client,
        name="Juniper Row Bakery",
        template=install.template,
        copy_bank_rules=True,
        copy_memorized_transactions=True,
    )
    assert r.status_code == 201, r.text
    assert r.json()["summary"] == "No bank rules. No memorized journal entries."


def test_the_sentence_counts_in_plain_words():
    assert ct.came_with_sentence({}) == ""
    assert (
        ct.came_with_sentence({"bank_rules": {"copied": 1, "left_out": 1}})
        == "1 bank rule (1 left out: without a vendor, customer or job it would "
        "do nothing)."
    )
    assert (
        ct.came_with_sentence(
            {
                "bank_rules": {"copied": 12, "left_out": 0},
                "memorized": {
                    "copied": 4,
                    "left_out_bills": 0,
                    "left_out_journal": 0,
                },
            }
        )
        == "12 bank rules. 4 memorized journal entries, paused."
    )
    assert (
        ct.came_with_sentence(
            {
                "memorized": {
                    "copied": 0,
                    "left_out_bills": 2,
                    "left_out_journal": 0,
                }
            }
        )
        == "No memorized journal entries (2 memorized bills left out: a bill "
        "names a vendor)."
    )


def test_either_choice_without_a_template_is_refused(install):
    client = install.sign_in("pat", install.password)
    before = sorted(p.name for p in (install.data / "companies").iterdir())
    for choice in ("copy_bank_rules", "copy_memorized_transactions"):
        r = _make(client, name="Alder Street Toys", **{choice: True})
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == ct.EXTRAS_NEED_A_TEMPLATE
    assert sorted(p.name for p in (install.data / "companies").iterdir()) == before


def test_the_choices_are_an_administrators_of_the_template_only(install):
    """Exactly as Start from: a bookkeeper here, and an administrator here
    who is a bookkeeper there, bring nothing and make nothing."""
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
    _add_extras(install.data, other, _ids_of(install.data, other))

    lee = install.sign_in("lee", install.password)
    r = _make(
        lee, name="Alder Street Toys", template=install.template, copy_bank_rules=True
    )
    assert r.status_code == 403, r.text
    kim = install.sign_in("kim", install.password)
    r = _make(
        kim,
        name="Alder Street Toys",
        template=other,
        copy_bank_rules=True,
        copy_memorized_transactions=True,
    )
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == ct.TEMPLATE_NOT_YOURS
    assert not list((install.data / "companies").glob("alder-street-toys.db*"))

    # its administrator brings them from the other company
    pat = install.sign_in("pat", install.password)
    r = _make(
        pat,
        name="Alder Street Toys",
        template=other,
        copy_bank_rules=True,
        copy_memorized_transactions=True,
    )
    assert r.status_code == 201, r.text
    assert r.json()["summary"] == ALL_RULES_SENTENCE + " " + MEMORIZED_SENTENCE


def _ids_of(data, filename):
    found = dict(
        _rows(
            data,
            filename,
            "SELECT account_number, id FROM accounts "
            "WHERE account_number IN ('4110', '4111')",
        )
    )
    return {"fees_id": found["4110"], "sub_id": found["4111"]}


def test_an_api_token_brings_nothing(install):
    """A token is refused a template as before, whatever it asks to bring:
    the choices are read only after that refusal."""
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.routes.companies import _template_for

    request = SimpleNamespace(
        state=SimpleNamespace(token_principal={"role": "admin"}),
        session={},
    )
    read = []
    real = ct.read_template
    try:
        ct.read_template = lambda *a, **k: read.append(k) or real(*a, **k)
        with pytest.raises(HTTPException) as refused:
            _template_for(
                request, None, install.template, bank_rules=True, memorized=True
            )
    finally:
        ct.read_template = real
    assert refused.value.status_code == 403
    assert read == []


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


def test_the_form_offers_the_two_choices_only_with_a_company_chosen():
    src = (ROOT / "app" / "static" / "js" / "companies.js").read_text(encoding="utf-8")
    # the two boxes, neither ticked to start with
    boxes = src.split("_extrasHTML(prefix) {", 1)[1].split("\n    },", 1)[0]
    for name in ("copy_bank_rules", "copy_memorized_transactions"):
        assert f'type="checkbox" name="{name}"' in boxes
    assert "checked" not in boxes
    assert "paused" in boxes and "left out" in boxes
    # on the form they sit in one form group that starts hidden (a form
    # group is one of the two things the hidden attribute hides in this
    # app's CSS)
    form = src.split("async showCreate()", 1)[1].split("async create(", 1)[0]
    assert 'class="form-group full-width" id="new-company-extras" hidden>' in form
    assert "CompaniesPage._extrasHTML('new-company')" in form
    css = (ROOT / "app" / "static" / "css" / "style.css").read_text(encoding="utf-8")
    assert ".form-group[hidden] { display: none; }" in css
    chosen = src.split("    templateChosen(select) {", 1)[1].split("async create(", 1)[
        0
    ]
    assert "#new-company-extras" in chosen and "extras.hidden = !select.value" in chosen
    create = src.split("async create(", 1)[1].split("const CompanyBulkPage", 1)[0]
    assert "copy_bank_rules" in create and "copy_memorized_transactions" in create
    assert "made.summary" in create
