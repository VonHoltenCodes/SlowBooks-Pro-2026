"""A file in another layout is refused whole on CSV Import/Export (#1500).

The chart of accounts import was given QuickBooks Online's Account List,
whose heading row is (as the issue gives it)

    Account number,Account name,Account type,Detail type,Description,
    Currency,QuickBooks balance,Bank balance

Its Account number, Account name, Account type and Detail type headings
matched the chart import's own, so each row was read, and a row's Detail
type in QuickBooks' words was refused as unknown: of a few accounts the one
card account, whose detail type is spelled as ours, came in (and renamed the
2100 credit card account to its own name), with no word that the file was in
a layout this screen does not read. Other files did the same on the imports
beside it: a chart of accounts on the customer import made a customer of
every account.

Every import on the screen checks the heading row first, through one helper
(csv_import.layout_problem): the Account List is named and the person is
sent to Migrate Data; a heading row that is wholly another import's layout
here is named with the Entity Type that reads it; either way the sentence
names the headings this import reads and nothing is imported. A file this
import reads, extra columns and all, imports as before.

The Account List rows are made up; the second heading row is the
repository's own Account List fixture (tests/fixtures/qbo_export_numbered).
"""

import io
from pathlib import Path

from app.models.accounts import Account
from app.models.contacts import Customer
from app.models.items import Item

FIXTURES = Path(__file__).resolve().parent / "fixtures"

ACCOUNT_LIST = (
    "Account number,Account name,Account type,Detail type,Description,Currency,"
    "QuickBooks balance,Bank balance\n"
    "1000,Cash Box,Bank,Cash on hand,Petty cash,USD,100.00,100.00\n"
    "2150,Shop Card,Credit Card,Credit Card,,USD,-200.00,\n"
    "4050,Lessons,Income,Service/Fee Income,,USD,0.00,\n"
    "6100,Studio Rent,Expenses,Rent or Lease of Buildings,,USD,0.00,\n"
)
CHART = (
    "Number,Name,Type,Detail type,Balance,Active,System\n"
    "6150,Postage,expense,Expense,0.00,Y,N\n"
)
CONTACTS = "ID,Name,Company,Email,Phone,Address,City,State,ZIP\n1,Pat Doe,,,,,,,\n"


def _upload(client, entity, text, query=""):
    r = client.post(
        f"/api/csv/import/{entity}{query}",
        files={"file": ("list.csv", io.BytesIO(text.encode("utf-8")), "text/csv")},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _chart(db_session):
    db_session.expire_all()
    return sorted(
        (a.account_number or "", a.name) for a in db_session.query(Account).all()
    )


def test_the_account_list_is_refused_whole_and_sent_to_migrate_data(
    client, db_session, seed_accounts
):
    before = _chart(db_session)
    # the CSV screen applies the chart at once (dry_run=0)
    body = _upload(client, "accounts", ACCOUNT_LIST, "?dry_run=0")
    assert body["created"] == 0 and body["updated"] == 0, body
    [sentence] = body["errors"]
    assert sentence.startswith("This file is QuickBooks Online's Account List")
    assert '"Account name"' in sentence and '"QuickBooks balance"' in sentence
    assert "Migrate Data → QuickBooks Online export" in sentence
    assert (
        "reads Number, Name, Type, Detail type, Parent, Description, Active" in sentence
    )
    assert sentence.endswith("Nothing was imported.")
    # 2100 keeps its name; nothing was made
    assert _chart(db_session) == before


def test_the_account_list_under_its_title_rows_is_refused_too(
    client, db_session, seed_accounts
):
    before = _chart(db_session)
    text = (FIXTURES / "qbo_export_numbered" / "Pinecrest_Account_List.csv").read_text(
        encoding="utf-8"
    )
    body = _upload(client, "accounts", text, "?dry_run=0")
    [sentence] = body["errors"]
    assert sentence.startswith("This file is QuickBooks Online's Account List")
    assert '"Account #"' in sentence and '"Total balance"' in sentence
    assert _chart(db_session) == before


def test_the_list_imports_send_the_account_list_to_migrate_data(
    client, db_session, seed_accounts
):
    for entity in ("customers", "vendors", "items", "invoices"):
        body = _upload(client, entity, ACCOUNT_LIST)
        [sentence] = body["errors"]
        assert "QuickBooks Online's Account List" in sentence, (entity, sentence)
        assert "Migrate Data" in sentence
    assert db_session.query(Customer).count() == 0
    assert db_session.query(Item).count() == 0


def test_a_chart_of_accounts_is_not_made_into_customers_or_items(
    client, db_session, seed_accounts
):
    for entity in ("customers", "vendors", "items"):
        body = _upload(client, entity, CHART)
        assert body["created"] == 0, body
        [sentence] = body["errors"]
        assert '"Detail type"' in sentence
        assert "Choose Chart of Accounts as the Entity Type" in sentence
        assert sentence.endswith("Nothing was imported.")
    assert db_session.query(Customer).filter_by(name="Postage").count() == 0
    assert db_session.query(Item).filter_by(name="Postage").count() == 0


def test_a_name_and_address_list_is_not_made_into_items_or_accounts(
    client, db_session, seed_accounts
):
    before = _chart(db_session)
    body = _upload(client, "items", CONTACTS)
    assert "Choose Customers or Vendors as the Entity Type" in body["errors"][0]
    body = _upload(client, "accounts", CONTACTS, "?dry_run=0")
    assert "Choose Customers or Vendors as the Entity Type" in body["errors"][0]
    assert "needs Name with a Type or a Number" in body["errors"][0]
    assert db_session.query(Item).count() == 0
    assert _chart(db_session) == before


def test_a_file_in_the_imports_own_layout_still_imports(
    client, db_session, seed_accounts
):
    # other columns are ignored, as the screen's note says
    body = _upload(client, "customers", "Name,Email,Notes\nPat Doe,pat@example.com,x\n")
    assert body["created"] == 1 and body["errors"] == [], body
    body = _upload(client, "accounts", CHART, "?dry_run=0")
    assert body["errors"] == [], body
    assert ("6150", "Postage") in _chart(db_session)


def test_the_sentence_is_in_the_companys_words(client, db_session, seed_accounts):
    from app.services.settings_service import set_setting

    set_setting(db_session, "company_type", "nonprofit")
    db_session.commit()
    body = _upload(client, "items", CONTACTS)
    assert "Choose Donors or Vendors as the Entity Type" in body["errors"][0], body
    body = _upload(client, "customers", CHART)
    assert "The Donors import reads" in body["errors"][0], body
