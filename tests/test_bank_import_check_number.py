"""A bank file's check number is kept on the imported line.

An OFX, QFX or Web Connect file says which check a line paid (<CHECKNUM>).
The import read the line and dropped the number, so two checks for the same
amount on the same day could not be told apart and neither matched. The
number is kept now, by the file import and by any feed that has one, and the
matcher uses it as it already did for a CSV's Check # column."""

import io
from datetime import date
from decimal import Decimal

import pytest

from app.models.banking import BankTransaction
from app.models.bills import BillPayment
from app.services import ofx_import
from app.services.ofx_import import import_transactions, parse_ofx


def _file(lines: str) -> str:
    """An invented statement file from a fictional checking account."""
    return (
        "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nSECURITY:NONE\n"
        "ENCODING:USASCII\nCHARSET:1252\nCOMPRESSION:NONE\n"
        "OLDFILEUID:NONE\nNEWFILEUID:NONE\n\n<OFX>\n<SIGNONMSGSRSV1>\n<SONRS>\n"
        "<STATUS>\n<CODE>0\n<SEVERITY>INFO\n</STATUS>\n<DTSERVER>20260930120000\n"
        "<LANGUAGE>ENG\n</SONRS>\n</SIGNONMSGSRSV1>\n"
        "<BANKMSGSRSV1>\n<STMTTRNRS>\n<TRNUID>1\n<STATUS>\n<CODE>0\n"
        "<SEVERITY>INFO\n</STATUS>\n<STMTRS>\n<CURDEF>USD\n<BANKACCTFROM>\n"
        "<BANKID>1\n<ACCTID>42\n<ACCTTYPE>CHECKING\n</BANKACCTFROM>\n"
        "<BANKTRANLIST>\n<DTSTART>20260901\n<DTEND>20260930\n"
        + lines
        + "</BANKTRANLIST>\n<LEDGERBAL>\n<BALAMT>100.00\n<DTASOF>20260930\n"
        "</LEDGERBAL>\n</STMTRS>\n</STMTTRNRS>\n</BANKMSGSRSV1>\n</OFX>\n"
    )


def _line(fitid, amount, name, checknum=None, day="20260906"):
    check = f"<CHECKNUM>{checknum}\n" if checknum is not None else ""
    return (
        f"<STMTTRN>\n<TRNTYPE>CHECK\n<DTPOSTED>{day}120000\n<TRNAMT>{amount}\n"
        f"<FITID>{fitid}\n{check}<NAME>{name}\n</STMTTRN>\n"
    )


TWO = _file(
    _line("F1", "-450.00", "CHECK", checknum="1051")
    + _line("F2", "-12.50", "CARD PURCHASE")
)


def test_the_file_reader_keeps_the_check_number():
    first, second = parse_ofx(TWO)
    assert (first["fitid"], first["check_number"]) == ("F1", "1051")
    assert second["check_number"] is None


def test_the_reader_without_the_library_keeps_it_too():
    first, second = ofx_import._parse_ofx_fallback(TWO)
    assert (first["fitid"], first["check_number"]) == ("F1", "1051")
    assert second["check_number"] is None


def test_spaces_are_dropped_and_an_overlong_one_is_left_out():
    spaced, long = parse_ofx(
        _file(
            _line("F1", "-1.00", "CHECK", checknum=" 0042 ")
            + _line("F2", "-1.00", "CHECK", checknum="9" * 51)
        )
    )
    # as the bank wrote it, leading zeros and all
    assert spaced["check_number"] == "0042"
    assert long["check_number"] is None


@pytest.fixture
def two_checks(client, seed_accounts):
    """Two checks for $450.00 written the same day, numbers 1050 and 1051."""
    vendor = client.post(
        "/api/vendors",
        json={
            "name": "Sign Shop",
            "default_expense_account_id": seed_accounts["6000"].id,
        },
    ).json()
    paid = {}
    for number in ("1050", "1051"):
        bill = client.post(
            "/api/bills",
            json={
                "vendor_id": vendor["id"],
                "bill_number": f"SS-{number}",
                "date": "2026-09-02",
                "lines": [
                    {
                        "description": "Vinyl",
                        "quantity": 1,
                        "rate": 450,
                        "account_id": seed_accounts["6000"].id,
                    }
                ],
            },
        )
        assert bill.status_code == 201, bill.text
        pay = client.post(
            "/api/bill-payments",
            json={
                "vendor_id": vendor["id"],
                "date": "2026-09-05",
                "amount": 450,
                "method": "check",
                "check_number": number,
                "pay_from_account_id": seed_accounts["1000"].id,
                "allocations": [{"bill_id": bill.json()["id"], "amount": 450}],
            },
        )
        assert pay.status_code == 201, pay.text
        paid[number] = pay.json()["id"]
    feed = client.post(
        "/api/banking/accounts",
        json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
    )
    assert feed.status_code == 201, feed.text
    return feed.json()["id"], paid


def _upload(client, feed_id, text):
    r = client.post(
        f"/api/bank-import/import/{feed_id}",
        files={
            "file": ("statement.qfx", io.BytesIO(text.encode()), "application/x-ofx")
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_a_paid_check_finds_the_check_written_by_its_number(
    client, db_session, two_checks
):
    feed_id, paid = two_checks
    result = _upload(client, feed_id, _file(_line("F1", "-450.00", "CHECK", "1051")))
    assert (result["imported"], result["matched"]) == (1, 1)
    line = db_session.query(BankTransaction).one()
    assert line.check_number == "1051"
    payment = db_session.get(BillPayment, paid["1051"])
    assert line.transaction_id == payment.transaction_id


def test_without_a_number_two_alike_stay_unmatched(client, db_session, two_checks):
    # the same line with no <CHECKNUM>: two checks fit equally, so no guess
    feed_id, _paid = two_checks
    result = _upload(client, feed_id, _file(_line("F1", "-450.00", "CHECK")))
    assert (result["imported"], result["matched"]) == (1, 0)
    line = db_session.query(BankTransaction).one()
    assert line.check_number is None and line.match_status == "unmatched"


def test_the_preview_shows_it(client):
    r = client.post(
        "/api/bank-import/preview",
        files={
            "file": ("statement.qfx", io.BytesIO(TWO.encode()), "application/x-ofx")
        },
    )
    assert r.status_code == 200, r.text
    assert [t["check_number"] for t in r.json()["transactions"]] == ["1051", None]


def test_a_feed_that_has_one_passes_it_through(client, db_session, two_checks):
    feed_id, paid = two_checks
    result = import_transactions(
        db_session,
        feed_id,
        [
            {
                "fitid": "feed-1",
                "date": date(2026, 9, 6),
                "amount": Decimal("-450.00"),
                "payee": "CHECK",
                "memo": "",
                "check_number": "1050",
            }
        ],
        import_source="simplefin",
    )
    assert result["matched"] == 1
    line = db_session.query(BankTransaction).one()
    payment = db_session.get(BillPayment, paid["1050"])
    assert (line.check_number, line.transaction_id) == ("1050", payment.transaction_id)
