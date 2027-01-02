"""An imported paycheck is read by the payroll access rule (#1934).

QuickBooks Desktop's Transaction Detail by Account brings each paycheck in
as a journal entry named for the employee, its wages, withholding and net
pay on the lines. Pay is an administrator's to read, so a sign-in without
payroll access is given the entry and its amounts without the name, as it
is given SlowBooks Pro's own labor and time-off entries (2.34.1). The entry
is pay by the Type QuickBooks gave it, which the import keeps; a liability
check pays an agency and reads as it was imported.

The file is made up: two paychecks for two made-up employees, a liability
check, a check to a supplier and a deposit. Each read is made as an
administrator, then as a Bookkeeper and as a Read-only sign-in.
"""

from datetime import date

import pytest

from app.models.transactions import Transaction, TransactionLine
from app.services import imported_pay, labor_text
from app.services.ai_tools import search_transactions
from app.services.entry_text import header_text
from app.services.qb_ledger_import import SOURCE_TYPE
from tests.qb_ledger_files import build, grand, heading, row, send, total
from tests.test_labor_rate_readers_2341 import _reader

ANN, BO = "Ann Crew", "Bo Rigger"
AGENCY, SUPPLIER, PAYER = "State Revenue Office", "Harbor Supply", "Walk-in"
MEMO = "Regular pay for Bo Rigger"
YEAR = "start_date=2024-01-01&end_date=2024-12-31"
READERS = ("bookkeeper", "readonly")


def _file(names) -> bytes:
    bank, wages, held, supplies, income = names
    rows = [
        heading(bank),
        row("Paycheck", "01/12/2024", "2001", ANN, "", "-SPLIT-", "", "812.40"),
        row("Paycheck", "01/12/2024", "2002", BO, MEMO, "-SPLIT-", "", "655.25"),
        row("Liability Check", "01/15/2024", "2003", AGENCY, "", held, "", "332.35"),
        row(
            "Check", "01/16/2024", "2004", SUPPLIER, "Shop rags", supplies, "", "41.10"
        ),
        row("Deposit", "01/17/2024", "", PAYER, "Counter sale", income, "300.00", ""),
        total(bank, "300.00", "1,841.10"),
        heading(wages),
        row("Paycheck", "01/12/2024", "2001", ANN, "", bank, "1,000.00", ""),
        row("Paycheck", "01/12/2024", "2002", BO, MEMO, bank, "800.00", ""),
        total(wages, "1,800.00", ""),
        heading(held),
        row("Paycheck", "01/12/2024", "2001", ANN, "", bank, "", "187.60"),
        row("Paycheck", "01/12/2024", "2002", BO, MEMO, bank, "", "144.75"),
        row("Liability Check", "01/15/2024", "2003", AGENCY, "", bank, "332.35", ""),
        total(held, "332.35", "332.35"),
        heading(supplies),
        row("Check", "01/16/2024", "2004", SUPPLIER, "Shop rags", bank, "41.10", ""),
        total(supplies, "41.10", ""),
        heading(income),
        row("Deposit", "01/17/2024", "", PAYER, "Counter sale", bank, "", "300.00"),
        total(income, "", "300.00"),
        grand("2,473.45", "2,473.45"),
    ]
    return build(rows)


@pytest.fixture()
def books(client, db_session, seed_accounts):
    """The file imported, and what the reads below are asked about."""
    numbers = ("1000", "6110", "2300", "6400", "4000")
    accounts = [seed_accounts[n] for n in numbers]
    result = send(client, _file([a.name for a in accounts]))
    assert result["errors"] == [], result
    assert result["journals"] == 5, result
    entries = {
        t.reference or "deposit": t
        for t in db_session.query(Transaction).filter(
            Transaction.source_type == SOURCE_TYPE
        )
    }
    assert sorted(entries) == ["2001", "2002", "2003", "2004", "deposit"]
    return {
        "bank": accounts[0].id,
        "wages": accounts[1].id,
        "ids": {key: t.id for key, t in entries.items()},
    }


@pytest.fixture()
def readers(client, db_session, books):
    return {role: _reader(client, db_session, role, "login") for role in READERS}


def _reads(books):
    """Every read that carries an imported entry's name or a line's text."""
    return [
        f"/api/journal?{YEAR}&limit=200",
        f"/api/journal/{books['ids']['2001']}",
        f"/api/journal/{books['ids']['2002']}",
        f"/api/reports/general-ledger?{YEAR}",
        f"/api/reports/general-ledger/csv?{YEAR}",
        f"/api/banking/check-register?account_id={books['bank']}&{YEAR}",
        f"/api/reports/account-transactions?account_id={books['wages']}&{YEAR}",
        f"/api/reports/account-transactions/csv?account_id={books['wages']}&{YEAR}",
        f"/api/reports/profit-loss-detail?{YEAR}",
        f"/api/reports/profit-loss-detail/csv?{YEAR}",
        "/api/search?q=1000.00",
        "/api/search?q=2002",
        "/api/audit?limit=500",
    ]


def _numbers(value):
    """Every number in an answer, in order: the amounts and the ids."""
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [round(float(value), 2)]
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numbers(v)]
    if isinstance(value, list):
        return [n for v in value for n in _numbers(v)]
    return []


def _found(reader, words):
    """Find's transactions for the words; the section is left out when
    there are none."""
    read = reader.get("/api/search", params={"q": words})
    assert read.status_code == 200, read.text
    return read.json().get("transactions", [])


def test_the_import_keeps_what_it_read(books, db_session):
    """Nothing stored is changed: the name is on the entry and its lines."""
    ann = db_session.get(Transaction, books["ids"]["2001"])
    assert (ann.description, ann.source_kind) == (ANN, "Paycheck")
    texts = [
        text
        for (text,) in db_session.query(TransactionLine.description).filter(
            TransactionLine.transaction_id == books["ids"]["2002"]
        )
    ]
    assert texts == [MEMO] * 3
    assert imported_pay.is_pay(ann)
    assert not imported_pay.is_pay(db_session.get(Transaction, books["ids"]["2003"]))
    assert not imported_pay.is_pay(db_session.get(Transaction, books["ids"]["2004"]))


def test_an_administrator_reads_the_paychecks_as_imported(client, books):
    for address in _reads(books):
        read = client.get(address)
        assert read.status_code == 200, (address, read.text)
        if "q=2002" in address or address.endswith(str(books["ids"]["2002"])):
            assert BO in read.text, address
        elif "q=1000.00" in address or address.endswith(str(books["ids"]["2001"])):
            assert ANN in read.text, address
        else:
            assert ANN in read.text and BO in read.text, address


@pytest.mark.parametrize("role", READERS)
def test_a_reader_without_payroll_reads_the_amounts_and_not_the_names(
    client, books, readers, role
):
    for address in _reads(books):
        whole = client.get(address)
        read = readers[role].get(address)
        if "/api/audit" in address and role == "readonly":
            # the audit log is not a Read-only sign-in's to read at all
            assert read.status_code == 403, read.text
            continue
        assert read.status_code == 200, (address, read.text)
        for words in (ANN, BO, "Crew", "Rigger", "Regular pay"):
            assert words not in read.text, (address, words)
        assert "Paycheck" in read.text, address
        if "/csv" in address:
            # the same rows and the same figures, the names apart
            assert len(read.text.splitlines()) == len(whole.text.splitlines())
            for figure in ("1,000.00", "800.00"):
                assert (figure in whole.text) == (figure in read.text), address
            plain = whole.text.replace(MEMO, "Paycheck")
            plain = plain.replace(ANN, "Paycheck").replace(BO, "Paycheck")
            assert read.text == plain, address
        elif "/api/audit" not in address:
            # the audit log lists by its own reader's rows; the rest give
            # every amount the administrator is given
            assert _numbers(read.json()) == _numbers(whole.json()), address


@pytest.mark.parametrize("role", READERS)
def test_the_liability_check_and_ordinary_entries_read_as_imported(
    client, books, readers, role
):
    for address in _reads(books):
        if "/api/search" in address or "/api/journal/" in address:
            continue
        if "account_id" in address and "check-register" not in address:
            continue  # the wages account holds the paychecks only
        if "/api/audit" in address and role == "readonly":
            continue  # refused, as the test above says
        read = readers[role].get(address)
        assert SUPPLIER in read.text, address
        # the liability check moves no income or expense
        assert (AGENCY in read.text) == ("profit-loss" not in address), address
    for key, name in (("2003", AGENCY), ("2004", SUPPLIER), ("deposit", PAYER)):
        address = f"/api/journal/{books['ids'][key]}"
        assert readers[role].get(address).json() == client.get(address).json()
    assert _found(readers[role], SUPPLIER) == _found(client, SUPPLIER)
    assert [t["id"] for t in _found(readers[role], SUPPLIER)] == [books["ids"]["2004"]]
    assert _found(readers[role], AGENCY) == _found(client, AGENCY)
    assert [t["id"] for t in _found(readers[role], AGENCY)] == [books["ids"]["2003"]]


@pytest.mark.parametrize("role", READERS)
def test_find_by_the_employees_name_does_not_confirm_a_paycheck(
    client, books, readers, role
):
    for words in (ANN, "Crew", BO, "rigger", "Regular pay"):
        assert _found(client, words), words
        assert _found(readers[role], words) == [], words
    # by its number or its amount the entry is found, unnamed
    for words, key in (("2001", "2001"), ("800.00", "2002")):
        (hit,) = _found(readers[role], words)
        assert hit["id"] == books["ids"][key]
        assert hit["description"] == "Paycheck"
        assert hit["payee"] == "Paycheck"
        assert hit["memo"] == "Paycheck"


def test_the_bank_register_names_the_row_paycheck(client, books, readers):
    address = f"/api/banking/check-register?account_id={books['bank']}&{YEAR}"
    whole = {e["transaction_id"]: e for e in client.get(address).json()["entries"]}
    read = {
        e["transaction_id"]: e
        for e in readers["bookkeeper"].get(address).json()["entries"]
    }
    ann, bo, agency = (books["ids"][k] for k in ("2001", "2002", "2003"))
    assert whole[ann]["payee"] == ANN and whole[bo]["payee"] == BO
    assert whole[bo]["memo"] == MEMO
    assert read[ann]["payee"] == read[bo]["payee"] == "Paycheck"
    assert read[bo]["memo"] == "Paycheck"
    assert read[agency] == whole[agency]
    for key in (ann, bo):
        for field in ("debit", "credit", "amount", "running_balance", "reference"):
            assert read[key][field] == whole[key][field]


def test_the_void_of_an_imported_paycheck_is_pay_too(client, books, readers):
    made = client.post(f"/api/journal/{books['ids']['2001']}/void")
    assert made.status_code in (200, 201), made.text
    address = f"/api/reports/general-ledger?{YEAR}"
    assert f"VOID: {ANN}" in client.get(address).text
    for role in READERS:
        read = readers[role].get(address)
        assert "Crew" not in read.text, role
        assert "VOID: Paycheck" in read.text, role
        assert _found(readers[role], "Crew") == []
    assert "Crew" in client.get("/api/audit?limit=500").text
    audit = readers["bookkeeper"].get("/api/audit?limit=500")
    assert audit.status_code == 200, audit.text
    assert "Crew" not in audit.text and "VOID: Paycheck" in audit.text


# ---- the files (the 2.35.0 gate) -------------------------------------------

IIF_JOURNAL = "/api/iif/export/journal-entries?date_from=2024-01-01&date_to=2024-12-31"


def _file_readers(client, db_session):
    """The readers the gate asked as: a Read-only API token, a Bookkeeper's
    without Can run payroll, and the same two roles signed in."""
    made = {
        f"{role} {how}": _reader(client, db_session, role, how)
        for role in READERS
        for how in ("token", "login")
    }
    assert len(made) == 4
    return made


def test_the_iif_journal_export_names_no_employee_without_payroll_access(
    client, db_session, books
):
    """The journal entries as a QuickBooks file: the rows, accounts, amounts
    and numbers every reader is given, the paychecks' names and memos only
    to one who may see payroll."""
    whole = client.get(IIF_JOURNAL)
    assert whole.status_code == 200, whole.text
    assert ANN in whole.text and whole.text.count(MEMO) == 3
    plain = whole.text.replace(MEMO, "Paycheck").replace(ANN, "Paycheck")
    assert BO not in plain
    readers = _file_readers(client, db_session)
    for name, reader in readers.items():
        read = reader.get(IIF_JOURNAL)
        assert read.status_code == 200, (name, read.text)
        for words in (ANN, BO, "Crew", "Rigger", "Regular pay"):
            assert words not in read.text, (name, words)
        assert read.text == plain, name
        # the liability check, the supplier's check and the deposit as
        # imported (the file carries a line's memo, else the entry's name)
        for words in (AGENCY, "Shop rags", "Counter sale"):
            assert words in read.text, (name, words)
        for figure in ("1000.00", "-812.40", "800.00", "-655.25"):
            assert figure in read.text, (name, figure)
    # the whole-company file carries the same journal rows
    everything = client.get("/api/iif/export/all")
    assert everything.status_code == 200 and ANN in everything.text
    for name, reader in readers.items():
        read = reader.get("/api/iif/export/all")
        assert read.status_code == 200, (name, read.text)
        for words in ("Crew", "Rigger", "Regular pay"):
            assert words not in read.text, (name, words)
        assert read.text == everything.text.replace(MEMO, "Paycheck").replace(
            ANN, "Paycheck"
        ), name


def test_a_reader_who_may_see_payroll_exports_the_journal_as_imported(
    client, db_session, books
):
    whole = client.get(IIF_JOURNAL)
    paid = _reader(client, db_session, "bookkeeper", "token", allow_payroll=True)
    read = paid.get(IIF_JOURNAL)
    assert read.status_code == 200, read.text
    assert read.text == whole.text
    # the rows as the import stored them: the name or the memo on each line
    rows = [line.split("\t") for line in whole.text.splitlines()]
    memos = [r[7] for r in rows if r[0] in ("TRNS", "SPL") and r[6] in ("2001", "2002")]
    assert memos == [ANN] * 3 + [MEMO] * 3
    assert paid.get("/api/iif/export/all").text == (
        client.get("/api/iif/export/all").text
    )


def test_the_ai_assistant_is_given_a_paycheck_without_the_name(books, db_session):
    by_name = search_transactions(db_session, description="Crew")
    assert by_name["results"] == []
    by_number = search_transactions(db_session, description="2001")
    assert [r["description"] for r in by_number["results"]] == ["Paycheck"]
    agency = search_transactions(db_session, description=AGENCY)
    assert [r["description"] for r in agency["results"]] == [AGENCY]


def test_an_entry_is_pay_by_its_stored_type_alone(db_session, seed_accounts):
    """Not by its words or accounts: the same entry with another Type, or
    from another source, reads as it is."""
    wages, bank = seed_accounts["6110"], seed_accounts["1000"]

    def entry(source_type, kind):
        txn = Transaction(
            date=date(2024, 2, 1),
            description=ANN,
            source_type=source_type,
            source_kind=kind,
        )
        db_session.add(txn)
        db_session.flush()
        for account, debit, credit in ((wages, 10, 0), (bank, 0, 10)):
            db_session.add(
                TransactionLine(
                    transaction_id=txn.id,
                    account_id=account.id,
                    debit=debit,
                    credit=credit,
                    description=ANN,
                )
            )
        db_session.commit()
        return txn

    pay = [
        entry(SOURCE_TYPE, kind) for kind in ("Paycheck", " paycheque ", "YTD Adjust")
    ]
    other = [
        entry(SOURCE_TYPE, "Liability Check"),
        entry(SOURCE_TYPE, "Check"),
        entry(SOURCE_TYPE, None),
        entry("journal", "Paycheck"),
        entry(None, None),
    ]
    found = {
        t.id
        for t in db_session.query(Transaction).filter(
            imported_pay.is_pay_clause(Transaction)
        )
    }
    assert found == {t.id for t in pay}
    assert all(imported_pay.is_pay(t) for t in pay)
    assert not any(imported_pay.is_pay(t) for t in other)
    assert all(header_text(t) == ANN for t in pay + other)
    db_session.info[labor_text.INFO_KEY] = True
    try:
        assert [header_text(t) for t in pay] == ["Paycheck", "paycheque", "YTD Adjust"]
        assert all(header_text(t) == ANN for t in other)
    finally:
        db_session.info.pop(labor_text.INFO_KEY, None)
