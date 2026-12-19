"""Renaming an account the app posts to on its own keeps it that account (#1432).

The accounts the app makes for itself on first need (the nonprofit net-asset,
in-kind and bad-debt accounts, the construction accounts, the cash-basis
unapplied accounts, the payment clearing and processor-fee accounts, the
job-costing applied-cost accounts, Opening Balance Equity off its number)
were found by their display name. Renaming one in the Chart of Accounts or
by a chart import made the next posting create a second account under the
old name and post there, splitting the balance, and the reports and Books
Check rows that read the account by name read only the new one.

Each role's account is now remembered by its id (`system_accounts`): made
or adopted once, found by id after that, so a rename only changes its name.
"""

import io
from datetime import date
from decimal import Decimal

import pytest

from app.models.accounts import Account, AccountType
from app.models.job_costing import CostType
from app.services import accounting, cash_basis
from app.services.books_check import books_check
from app.services.payments import clearing

ON = date(2026, 11, 2)


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _rename(client, account_id, name):
    return _ok(client.put(f"/api/accounts/{account_id}", json={"name": name}))


def _accounts(db):
    db.expire_all()
    return db.query(Account).count()


def _construction(number):
    return lambda db: accounting.ensure_construction_account(db, number).id


# (label, getter): every place the app finds or makes one of its own accounts
# on first need and posts to it. The getter is the entry point the posting
# code calls.
ROLE_GETTERS = [
    (
        "net assets without donor restrictions",
        accounting.get_net_assets_without_restriction_id,
    ),
    (
        "net assets with donor restrictions",
        accounting.get_net_assets_with_restriction_id,
    ),
    ("in-kind contributions", accounting.get_in_kind_income_account_id),
    ("bad debt (seeded 6960)", accounting.get_bad_debt_account_id),
    *[
        (f"construction {number} {name}", _construction(number))
        for number, name, _t, _d in accounting.CONSTRUCTION_ACCOUNTS
    ],
    ("contract revenue default", accounting.get_contract_revenue_account_id),
    ("unapplied cash payment income", cash_basis.unapplied_income_id),
    ("unapplied cash bill payment expense", cash_basis.unapplied_expense_id),
    *[
        (f"{p} clearing", lambda db, p=p: clearing.clearing_account_id(db, p))
        for p in ("stripe", "paypal", "square")
    ],
    ("merchant account fees", lambda db: clearing.fee_account_id(db, "stripe")),
]


@pytest.mark.parametrize(
    "label,getter", ROLE_GETTERS, ids=[label for label, _g in ROLE_GETTERS]
)
def test_a_renamed_account_is_still_the_one_posted_to(
    client, db_session, seed_accounts, label, getter
):
    first = getter(db_session)
    db_session.commit()
    _rename(client, first, f"Renamed {label}"[:200])
    before = _accounts(db_session)
    again = getter(db_session)
    db_session.commit()
    assert again == first, f"{label}: a second account was made after the rename"
    assert _accounts(db_session) == before


def test_opening_balance_equity_without_its_number_survives_a_rename(
    client, db_session, seed_accounts
):
    # the chart's own 3900 is an expense, so Opening Balance Equity is made
    # with no number and was then found by name alone
    db_session.add(
        Account(name="Freight Expense", account_number="3900", account_type="expense")
    )
    db_session.commit()
    first = accounting.get_opening_balance_equity_id(db_session)
    db_session.commit()
    _rename(client, first, "Opening Balances")
    before = _accounts(db_session)
    assert accounting.get_opening_balance_equity_id(db_session) == first
    db_session.commit()
    assert _accounts(db_session) == before


def test_renamed_offset_accounts_are_still_the_cost_types_offsets(
    client, db_session, seed_accounts
):
    _ok(client.post("/api/cost-types/setup-offsets"))
    db_session.expire_all()
    labor = db_session.query(Account).filter_by(name="Applied Labor Cost").one()
    overhead = db_session.query(Account).filter_by(name="Applied Overhead").one()
    _rename(client, labor.id, "Labor Applied to Jobs")
    _rename(client, overhead.id, "Overhead Applied to Jobs")
    _ok(
        client.post(
            "/api/cost-types",
            json={"code": "crew", "name": "Crew", "is_labor": True},
        )
    )
    _ok(client.post("/api/cost-types", json={"code": "site", "name": "Site"}))
    before = _accounts(db_session)
    _ok(client.post("/api/cost-types/setup-offsets"))
    assert _accounts(db_session) == before
    crew = db_session.query(CostType).filter_by(code="crew").one()
    site = db_session.query(CostType).filter_by(code="site").one()
    assert crew.offset_account_id == labor.id
    assert site.offset_account_id == overhead.id


def test_the_job_costs_fallback_account_survives_a_rename(
    client, db_session, seed_accounts
):
    # a chart with no cost-of-goods account the cost types can default to
    for number in ("5000", "5100", "5200", "5300"):
        seed_accounts[number].account_type = AccountType.EXPENSE
    db_session.commit()
    _ok(client.post("/api/cost-types/setup-offsets"))
    db_session.expire_all()
    job_costs = db_session.query(Account).filter_by(name="Job Costs").one()
    _rename(client, job_costs.id, "Costs of Jobs")
    _ok(client.post("/api/cost-types", json={"code": "site", "name": "Site"}))
    before = _accounts(db_session)
    _ok(client.post("/api/cost-types/setup-offsets"))
    assert _accounts(db_session) == before
    site = db_session.query(CostType).filter_by(code="site").one()
    assert site.default_account_id == job_costs.id


# ── reads: the reports and Books Check rows read the renamed account ───────


def _post(db, debit_id, credit_id, amount="100.00", job_id=None):
    accounting.create_journal_entry(
        db,
        ON,
        "Sample entry",
        [
            {
                "account_id": debit_id,
                "debit": Decimal(amount),
                "credit": Decimal("0"),
            },
            {
                "account_id": credit_id,
                "debit": Decimal("0"),
                "credit": Decimal(amount),
            },
        ],
        job_id=job_id,
    )
    db.commit()


def _construction_company(client):
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    _ok(client.post("/api/construction/setup"))


def test_retainage_report_and_books_check_read_renamed_retainage_accounts(
    client, db_session, seed_accounts
):
    from app.services.retainage_report import retainage_report

    _construction_company(client)
    recv = accounting.ensure_construction_account(db_session, "1150")
    pay = accounting.ensure_construction_account(db_session, "2050")
    cash = seed_accounts["1000"].id
    _post(db_session, recv.id, cash, "120.00")
    _post(db_session, cash, pay.id, "45.00")
    _rename(client, recv.id, "Retention Receivable")
    _rename(client, pay.id, "Retention Payable")
    db_session.expire_all()
    report = retainage_report(db_session, as_of=ON)
    assert report["books"] == {"receivable": 120.0, "payable": 45.0}
    rows = {r["key"]: r for r in books_check(db_session, ON)["rows"]}
    for key in ("retainage_receivable", "retainage_payable"):
        assert rows[key]["ok"] is not None, rows[key]["sentence"]


def test_use_tax_section_reads_the_renamed_account(client, db_session, seed_accounts):
    from app.routes.reports.payables_tax import _use_tax_section

    _construction_company(client)
    use_tax = accounting.ensure_construction_account(db_session, "2220")
    _post(db_session, seed_accounts["1000"].id, use_tax.id, "30.00")
    _rename(client, use_tax.id, "Use Tax Owed")
    db_session.expire_all()
    section = _use_tax_section(db_session, ON, ON)
    assert section["account_id"] == use_tax.id
    assert section["balance"] == 30.0


def test_nonprofit_reads_find_the_renamed_net_assets_account(
    client, db_session, seed_accounts
):
    with_id = accounting.get_net_assets_with_restriction_id(db_session)
    db_session.commit()
    _rename(client, with_id, "Restricted Net Assets")
    db_session.expire_all()
    found = accounting.find_nonprofit_account(db_session, "3400")
    assert found is not None and found.id == with_id


def test_payout_reads_find_the_renamed_clearing_and_fee_accounts(
    client, db_session, seed_accounts
):
    clr = clearing.clearing_account_id(db_session, "stripe")
    fee = clearing.fee_account_id(db_session, "stripe")
    db_session.commit()
    _rename(client, clr, "Card Processor Clearing")
    _rename(client, fee, "Card Processing Fees")
    db_session.expire_all()
    assert clearing.existing_clearing_account(db_session, "stripe").id == clr
    assert clearing.existing_fee_account(db_session, "stripe").id == fee


def test_wip_schedule_numbers_follow_the_renamed_accounts(
    client, db_session, seed_accounts
):
    from app.services.job_reports import WIP_UNDERBILLING_ACCOUNT, wip_account_numbers

    _construction_company(client)
    under = accounting.ensure_construction_account(db_session, "1360")
    db_session.commit()
    _rename(client, under.id, "Underbillings")
    db_session.expire_all()
    assert wip_account_numbers(db_session)[WIP_UNDERBILLING_ACCOUNT] == "1360"


def test_a_renamed_customer_deposits_account_is_still_kept_for_job_deposits(
    client, db_session, seed_accounts
):
    from app.services.customer_deposit_accounts import not_usable_because

    _construction_company(client)
    deposits = accounting.ensure_construction_account(db_session, "2210")
    db_session.commit()
    expected = not_usable_because(db_session, deposits)
    assert expected is not None
    _rename(client, deposits.id, "Job Deposits Held")
    db_session.expire_all()
    assert not_usable_because(db_session, db_session.get(Account, deposits.id)) == (
        expected
    )


# ── how the rename was made ────────────────────────────────────────────────


def _chart_csv(rows):
    body = "Number,Name,Type\n" + "".join(f"{r}\n" for r in rows)
    return {"file": ("chart.csv", io.BytesIO(body.encode()), "text/csv")}


def test_a_chart_import_rename_keeps_the_account(client, db_session, seed_accounts):
    _construction_company(client)
    recv = accounting.ensure_construction_account(db_session, "1150")
    db_session.commit()
    row = "1150,Retention Receivable,asset"
    plan = _ok(
        client.post("/api/csv/import/accounts?dry_run=1", files=_chart_csv([row]))
    )
    assert plan["row_errors"] == 0, plan
    db_session.expire_all()
    # the dry run renames nothing
    assert db_session.get(Account, recv.id).name == "Retainage Receivable"
    done = _ok(
        client.post("/api/csv/import/accounts?dry_run=0", files=_chart_csv([row]))
    )
    assert done["row_errors"] == 0, done
    db_session.expire_all()
    assert db_session.get(Account, recv.id).name == "Retention Receivable"
    before = _accounts(db_session)
    assert accounting.ensure_construction_account(db_session, "1150").id == recv.id
    db_session.commit()
    assert _accounts(db_session) == before


def test_an_older_companys_account_renamed_before_its_next_posting(
    client, db_session, seed_accounts
):
    # made by an older version: the original name, no record of its role yet
    old = Account(
        name="Retainage Payable",
        account_number="2050",
        account_type=AccountType.LIABILITY,
        is_system=True,
    )
    db_session.add(old)
    db_session.commit()
    _rename(client, old.id, "Retention Payable")
    before = _accounts(db_session)
    assert accounting.ensure_construction_account(db_session, "2050").id == old.id
    db_session.commit()
    assert _accounts(db_session) == before


def test_a_users_own_account_of_that_name_is_used_as_before(
    client, db_session, seed_accounts
):
    own = _ok(
        client.post(
            "/api/accounts",
            json={
                "name": "Merchant Account Fees",
                "account_number": "6215",
                "account_type": "expense",
            },
        )
    )
    assert clearing.fee_account_id(db_session, "stripe") == own["id"]
    db_session.commit()
    _rename(client, own["id"], "Card Fees")
    assert clearing.fee_account_id(db_session, "stripe") == own["id"]


def test_a_users_same_named_account_of_another_type_is_used_as_before(
    client, db_session, seed_accounts
):
    # today the app posts to an account of that name whatever its type; kept
    own = _ok(
        client.post(
            "/api/accounts",
            json={"name": "Stripe Clearing", "account_type": "liability"},
        )
    )
    assert clearing.clearing_account_id(db_session, "stripe") == own["id"]


# ── deleting one ───────────────────────────────────────────────────────────


def test_an_empty_role_account_may_be_deleted_and_is_made_again(
    client, db_session, seed_accounts
):
    fee = clearing.fee_account_id(db_session, "stripe")
    db_session.commit()
    _ok(client.delete(f"/api/accounts/{fee}"))
    db_session.expire_all()
    again = clearing.fee_account_id(db_session, "stripe")
    db_session.commit()
    acct = db_session.get(Account, again)
    assert acct is not None and acct.name == "Merchant Account Fees"


def test_a_role_account_with_postings_is_not_deleted(client, db_session, seed_accounts):
    fee = clearing.fee_account_id(db_session, "stripe")
    _post(db_session, fee, seed_accounts["1000"].id, "2.50")
    r = client.delete(f"/api/accounts/{fee}")
    assert r.status_code == 409, r.text
    assert "Deactivate it instead" in r.json()["detail"]


def test_the_wip_entry_posts_to_the_renamed_accounts(client, db_session, seed_accounts):
    from tests.test_wip_schedule_post import AS_OF, _setup_and_job

    _setup_and_job(client, db_session)  # over-billed 10,000
    db_session.expire_all()
    over = db_session.query(Account).filter_by(account_number="2060").one()
    revenue = db_session.query(Account).filter_by(account_number="4060").one()
    _rename(client, over.id, "Overbillings")
    _rename(client, revenue.id, "Revenue Adjusted for Progress")
    before = _accounts(db_session)
    r = client.post(f"/api/reports/wip-schedule/post?as_of={AS_OF}")
    assert r.status_code == 200, r.text
    assert _accounts(db_session) == before
    from app.models.transactions import TransactionLine

    posted = {
        ln.account_id
        for ln in db_session.query(TransactionLine).filter_by(
            transaction_id=r.json()["transaction_id"]
        )
    }
    assert posted == {over.id, revenue.id}


# ── the record itself ──────────────────────────────────────────────────────


def test_the_records_are_not_settings_a_person_sees(client, db_session, seed_accounts):
    from app.services import system_accounts

    clearing.fee_account_id(db_session, "stripe")
    db_session.commit()
    shown = _ok(client.get("/api/settings"))
    assert not [k for k in shown if k.startswith(system_accounts.SETTING_PREFIX)]
    # and a settings save cannot write one
    key = system_accounts.setting_key(system_accounts.FEE_ROLE)
    _ok(client.put("/api/settings", json={key: str(seed_accounts["1000"].id)}))
    assert clearing.fee_account_id(db_session, "stripe") != seed_accounts["1000"].id


def test_adoption_prefers_the_roles_type_then_the_oldest(db_session, seed_accounts):
    from app.services import system_accounts

    wrong = Account(name="Use Tax Payable", account_type=AccountType.EXPENSE)
    db_session.add(wrong)
    db_session.flush()
    right = Account(name="Use Tax Payable", account_type=AccountType.LIABILITY)
    later = Account(name="Use Tax Payable", account_type=AccountType.LIABILITY)
    db_session.add_all([right, later])
    db_session.commit()
    role = system_accounts.construction("2220")
    assert system_accounts.find(db_session, role).id == right.id
    assert system_accounts.ensure(db_session, role).id == right.id
    db_session.commit()
    # recorded: a rename of the other same-named ones changes nothing
    wrong.name = "Tools"
    db_session.commit()
    assert system_accounts.ensure(db_session, role).id == right.id


def test_renaming_a_same_named_account_that_is_not_the_one_found_records_nothing(
    client, db_session, seed_accounts
):
    from app.services import system_accounts

    first = Account(name="PayPal Clearing", account_type=AccountType.ASSET)
    second = Account(name="PayPal Clearing", account_type=AccountType.ASSET)
    db_session.add_all([first, second])
    db_session.commit()
    _rename(client, second.id, "PayPal Holding")
    db_session.expire_all()
    role = system_accounts.clearing("paypal")
    assert system_accounts.ensure(db_session, role).id == first.id


def test_role_of_names_the_role_under_any_name(client, db_session, seed_accounts):
    from app.services import system_accounts

    retainage = accounting.ensure_construction_account(db_session, "1150")
    db_session.commit()
    assert system_accounts.role_of(db_session, retainage) == "construction_1150"
    _rename(client, retainage.id, "Retention Receivable")
    db_session.expire_all()
    acct = db_session.get(Account, retainage.id)
    assert system_accounts.role_of(db_session, acct) == "construction_1150"
    assert system_accounts.role_of(db_session, seed_accounts["1000"]) is None


def test_every_role_is_made_under_its_own_name_and_type(db_session, seed_accounts):
    from app.services import system_accounts

    for role, spec in system_accounts.roles().items():
        acct = system_accounts.ensure(db_session, role)
        assert acct.name == spec.name, role
        assert acct.account_type == spec.account_type, role
    db_session.commit()
    names = [spec.name for spec in system_accounts.roles().values()]
    assert len(names) == len(set(names))


def test_a_company_split_in_an_older_version_keeps_posting_where_it_did(
    db_session, seed_accounts
):
    # renamed in an older version: the old account under its new name, and
    # the one the next posting made under the original name, with no record
    old = Account(
        name="Card Fees",
        account_number="6210",
        account_type=AccountType.EXPENSE,
        is_system=True,
    )
    remade = Account(
        name="Merchant Account Fees", account_type=AccountType.EXPENSE, is_system=True
    )
    db_session.add_all([old, remade])
    db_session.commit()
    before = _accounts(db_session)
    # nothing is merged or moved: posting goes on to the one it went to
    assert clearing.fee_account_id(db_session, "stripe") == remade.id
    db_session.commit()
    assert _accounts(db_session) == before
    assert db_session.get(Account, old.id).name == "Card Fees"
