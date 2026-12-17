"""An OFX file sent with no line breaks at all reads (header included).

A Wells Fargo QBO download comes as one line: "OFXHEADER:100DATA:OFXSGML
VERSION:102…<OFX>…</OFX>". ofxparse reads the header a line at a time and
split the run-together one on ":" into too many parts, so the file was
refused as "That file isn't a bank statement this can read". The body
reads fine on one line; the header gets its line breaks back."""

from app.models.banking import BankTransaction
from app.services.ofx_import import _split_run_together_header, parse_ofx
from tests.test_bank_import_bad_files import GOOD_OFX, _post, feed  # noqa: F401


def _one_line(content: bytes) -> bytes:
    """The same statement with every line break taken out, as the bank
    sends it."""
    return content.replace(b"\r", b"").replace(b"\n", b"")


ONE_LINE_OFX = _one_line(GOOD_OFX)


def test_the_one_line_file_has_no_line_break():
    assert b"\n" not in ONE_LINE_OFX and b"\r" not in ONE_LINE_OFX
    assert ONE_LINE_OFX.startswith(b"OFXHEADER:100DATA:OFXSGMLVERSION:102")


def test_a_one_line_file_parses_like_the_same_file_with_its_lines():
    got = parse_ofx(ONE_LINE_OFX.decode())
    want = parse_ofx(GOOD_OFX.decode())
    assert got == want
    assert [t["fitid"] for t in got] == ["A1", "A2"]


def test_a_one_line_file_previews_and_imports(client, db_session, feed):  # noqa: F811
    r = _post(client, "/api/bank-import/preview", ONE_LINE_OFX, name="statement.qbo")
    assert r.status_code == 200, r.text
    r = _post(
        client, f"/api/bank-import/import/{feed['id']}", ONE_LINE_OFX, name="x.qbo"
    )
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 2
    rows = {bt.import_id: bt for bt in db_session.query(BankTransaction).all()}
    assert set(rows) == {"A1", "A2"}
    assert rows["A1"].payee == "Coffee Roasters"


def test_the_header_gets_one_name_per_line_and_a_blank_line():
    fixed = _split_run_together_header(ONE_LINE_OFX.decode())
    header, _, body = fixed.partition("\r\n\r\n")
    assert header.split("\r\n") == [
        "OFXHEADER:100",
        "DATA:OFXSGML",
        "VERSION:102",
        "SECURITY:NONE",
        "ENCODING:USASCII",
        "CHARSET:1252",
        "COMPRESSION:NONE",
        "OLDFILEUID:NONE",
        "NEWFILEUID:NONE",
    ]
    assert body.startswith("<OFX>")
    # The body is left on its one line.
    assert "\n" not in body


def test_a_file_with_its_header_lines_is_left_alone():
    text = GOOD_OFX.decode()
    assert _split_run_together_header(text) is text
    crlf = text.replace("\n", "\r\n")
    assert _split_run_together_header(crlf) is crlf


def test_an_ofx2_xml_file_and_junk_are_left_alone():
    xml = '<?xml version="1.0"?><?OFX OFXHEADER="200" VERSION="220"?><OFX></OFX>'
    assert _split_run_together_header(xml) is xml
    for junk in ("", "no tags here", "DATA:OFXSGML<OFX>", "foo,bar\n1,2"):
        assert _split_run_together_header(junk) is junk


def test_a_cut_off_one_line_file_is_refused(client, db_session, feed):  # noqa: F811
    cut = ONE_LINE_OFX[: len(ONE_LINE_OFX) // 2]
    r = _post(client, "/api/bank-import/preview", cut)
    assert r.status_code == 400, r.text
