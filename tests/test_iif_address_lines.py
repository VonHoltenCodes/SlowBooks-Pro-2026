"""A QuickBooks Desktop list row's address lines (#1273).

The import reads a vendor's ADDR1-5, and a customer's when the row has no
bill-to lines, as it always did: ADDR1 the company (a customer's name line),
ADDR2 and ADDR3 the street, ADDR4 the city line. It departs from that only
where the old reading is certainly wrong: a vendor entered street-first, a
city line that is not on line 4, and a line 4 the old split cut in the wrong
place (a two-word postal code, a city line with no comma). A customer's
bill-to and ship-to come from QuickBooks' own bill-to and ship-to lines
(BADDR1-5, SADDR1-5). tests/test_iif_address_no_regression.py holds the
proof that nothing else changed. Every name and address below is made up,
apart from the QuickBooks sample file's."""

from pathlib import Path

import pytest

from app.services.iif_import import (
    _customer_fields,
    _strict_city_line,
    _vendor_fields,
    parse_iif,
)


def _v(**row):
    f = _vendor_fields(row)
    return f["company"], f["address1"], f["address2"], f["city"], f["state"], f["zip"]


def _c(**row):
    f = _customer_fields(row)
    return (
        f["bill_address1"],
        f["bill_address2"],
        f["bill_city"],
        f["bill_state"],
        f["bill_zip"],
    )


def _ship(**row):
    f = _customer_fields(row)
    return (
        f["ship_address1"],
        f["ship_address2"],
        f["ship_city"],
        f["ship_state"],
        f["ship_zip"],
    )


# ── the strict city line ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "line, expected",
    [
        ("Springfield, IL 62704", ("Springfield", "IL", "62704")),
        ("Springfield IL 62704-1234", ("Springfield", "IL", "62704-1234")),
        ("Bayshore CA  94326", ("Bayshore", "CA", "94326")),
        ("Springfield,IL 62704", ("Springfield", "IL", "62704")),
        ("East Bayshore CA 94327", ("East Bayshore", "CA", "94327")),
        ("St. Louis, MO 63101", ("St. Louis", "MO", "63101")),
        ("Coeur d'Alene, ID 83814", ("Coeur d'Alene", "ID", "83814")),
        ("Winston-Salem NC 27101", ("Winston-Salem", "NC", "27101")),
        ("Washington, DC 20001", ("Washington", "DC", "20001")),
        ("San Juan, PR 00901", ("San Juan", "PR", "00901")),
        ("APO AE 09012", ("APO", "AE", "09012")),
        ("Ottawa, ON  K1A 0B1", ("Ottawa", "ON", "K1A 0B1")),
        ("Toronto ON M5E1E5", ("Toronto", "ON", "M5E1E5")),
        ("Québec, QC G1R 4P5", ("Québec", "QC", "G1R 4P5")),
        # the code as written
        ("Bayshore, Ca 94400", ("Bayshore", "Ca", "94400")),
    ],
)
def test_a_strict_city_line(line, expected):
    assert _strict_city_line(line) == expected


@pytest.mark.parametrize(
    "line",
    [
        "Springfield, IL",  # no ZIP
        "Store ID 55012",  # a reference number with a label
        "Customer ID 10442",
        "Ref PA 19103",
        "Dept, MA 02110",
        "Springfield 62704",  # no state
        "IL 62704",  # no city
        "Springfield, Illinois 62704",  # a state spelled out
        "Springfield, ZZ 62704",  # not a state
        "Toronto, ON 12345",  # a province with a US ZIP
        "Springfield, IL M5E 1E5",  # a state with a postal code
        "Springfield, IL 6270",  # four digits
        "Springfield, IL 62704 USA",  # a country after it
        "Springfield, IL 62704 - 1234",
        "Albany, New York, 12207",
        "100 Main St, IL 62704",  # digits in the city
        "Suite 200, IL 62704",
        "Wildey, St Michael, Barbados",
        "",
    ],
)
def test_not_a_strict_city_line(line):
    assert _strict_city_line(line) is None


# ── as it always read ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "city_line, city, state, zipcode",
    [
        ("Joliet, IL 60435", "Joliet", "IL", "60435"),
        ("Joliet, IL 60435-1234", "Joliet", "IL", "60435-1234"),
        ("Astoria, OR", "Astoria", "OR", None),
        ("Springfield", "Springfield", None, None),
        # not a strict city line: split at its comma, as it always was
        ("Boston, MA 2108", "Boston", "MA", "2108"),
        ("Springfield, Illinois 62704", "Springfield", "Illinois", "62704"),
        ("OR 97000", "OR 97000", None, None),
        ("", None, None, None),
    ],
)
@pytest.mark.parametrize(
    "street1, street2", [("12 Elm St", ""), ("12 Elm St", "Suite 4"), ("", "")]
)
def test_a_row_laid_out_as_the_import_always_read_it_reads_the_same(
    city_line, city, state, zipcode, street1, street2
):
    """ADDR1 the company or name, ADDR2-3 the street, ADDR4 the city line:
    the layout the import read by position, and what SlowBooks exports."""
    row = {
        "NAME": "Pine Co",
        "ADDR1": "Pine Supply LLC",
        "ADDR2": street1,
        "ADDR3": street2,
        "ADDR4": city_line,
    }
    want = (street1 or None, street2 or None, city, state, zipcode)
    assert _v(**row) == ("Pine Supply LLC",) + want
    assert _c(**{**row, "COMPANYNAME": ""}) == want


def test_a_line_5_and_a_customers_first_line_stay_as_they_were():
    # a fifth line under a line 4 city line was never read, and still isn't
    assert _v(
        NAME="Pine Co",
        ADDR1="Pine Co",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
        ADDR5="Attn: AP",
    ) == ("Pine Co", "100 Main St", None, "Springfield", "IL", "62704")
    # a customer's first line is who the bill goes to, left off
    assert _c(
        NAME="Pine Co",
        ADDR1="Kim Wu",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
    ) == ("100 Main St", None, "Springfield", "IL", "62704")


def test_a_vendors_company_name_column_is_its_company():
    # when the first line is empty or the same name
    assert _v(NAME="Pine Co", COMPANYNAME="Pine Supply LLC")[:2] == (
        "Pine Supply LLC",
        None,
    )
    assert _v(NAME="Pine Co", COMPANYNAME="Pine Supply LLC", ADDR1="PINE SUPPLY LLC")[
        :2
    ] == ("Pine Supply LLC", None)
    # any other first line stays the company, as it always was, so a street,
    # a P.O. box or a contact on it is not lost
    assert _v(NAME="Pine Co", COMPANYNAME="Pine Supply LLC", ADDR1="Pine Co")[:2] == (
        "Pine Co",
        None,
    )
    assert _v(
        NAME="Birch Supply",
        COMPANYNAME="Birch Supply",
        ADDR1="PO Box 12",
        ADDR2="Dept 44",
        ADDR3="Joliet, IL 60435",
    ) == ("PO Box 12", "Dept 44", None, "Joliet", "IL", "60435")
    # blank, the first line is the company, as it always was
    assert _v(
        NAME="Bob's",
        COMPANYNAME="",
        ADDR1="Robert Smith Plumbing Inc",
        ADDR2="12 Elm St",
        ADDR4="Joliet, IL 60435",
    ) == ("Robert Smith Plumbing Inc", "12 Elm St", None, "Joliet", "IL", "60435")


# ── street-first ──────────────────────────────────────────────────────────


def test_a_vendor_entered_street_first():
    assert _v(
        NAME="Lakeside Golf Club",
        ADDR1="1200 Lakeshore Road",
        ADDR2="Springfield, IL  62704",
    ) == (None, "1200 Lakeshore Road", None, "Springfield", "IL", "62704")
    # a unit line between them, and a P.O. box
    assert _v(
        NAME="Harbor Freight Lines",
        COMPANYNAME="Harbor Freight Lines Inc",
        ADDR1="4410 Dock St",
        ADDR2="Suite 12",
        ADDR3="Tacoma WA 98421-1234",
    ) == (
        "Harbor Freight Lines Inc",
        "4410 Dock St",
        "Suite 12",
        "Tacoma",
        "WA",
        "98421-1234",
    )
    assert _v(NAME="Dayton Paper", ADDR1="P.O. Box 77", ADDR2="Dayton, OH 45401") == (
        None,
        "P.O. Box 77",
        None,
        "Dayton",
        "OH",
        "45401",
    )
    # every other line stays a street line
    assert _v(
        NAME="Dayton Paper",
        ADDR1="PO Box 77",
        ADDR2="Dayton, OH 45401",
        ADDR4="Rear dock",
    ) == (None, "PO Box 77", "Rear dock", "Dayton", "OH", "45401")


def test_a_customer_entered_street_first():
    assert _c(NAME="Diaz, Rosa", ADDR1="77 Elm Ct", ADDR2="Ottawa, ON K1A 0B1") == (
        "77 Elm Ct",
        None,
        "Ottawa",
        "ON",
        "K1A 0B1",
    )


@pytest.mark.parametrize(
    "row",
    [
        # the name, the company, the print-as name
        dict(NAME="1200 Club", ADDR1="1200 Club", ADDR2="Tacoma, WA 98421"),
        dict(
            NAME="C",
            COMPANYNAME="1200 Club",
            ADDR1="1200 club",
            ADDR2="Tacoma, WA 98421",
        ),
        dict(
            NAME="C", PRINTAS="1200 Club", ADDR1="1200 Club", ADDR2="Tacoma, WA 98421"
        ),
        # a company named with a number, the city line further down
        dict(NAME="Gym", ADDR1="24 Hour Fitness", ADDR3="Joliet, IL 60435"),
        # not a strict city line next
        dict(NAME="C", ADDR1="4410 Dock St", ADDR2="Tacoma, Washington 98421"),
        dict(
            NAME="C",
            ADDR1="4410 Dock St",
            ADDR2="Suite 12 North",
            ADDR3="Tacoma, WA 98421",
        ),
        # another city line below it
        dict(
            NAME="C",
            ADDR1="4410 Dock St",
            ADDR2="Tacoma, WA 98421",
            ADDR4="Seattle, WA 98101",
        ),
        # not a house number
        dict(NAME="C", ADDR1="One Dock St", ADDR2="Tacoma, WA 98421"),
    ],
)
def test_a_first_line_that_is_not_certainly_a_street_stays_the_company(row):
    got = _v(**row)
    assert got[0] == (row.get("COMPANYNAME") or row["ADDR1"])
    assert row["ADDR1"] not in got[1:]


# ── a city line that is not on line 4 ─────────────────────────────────────


def test_quickbooks_sample_vendors_take_the_city_line_on_line_3():
    path = Path(__file__).parent / "fixtures" / "sample_qbmac_opening_balances.iif"
    rows = parse_iif(path.read_text(encoding="utf-8", errors="replace"))["VEND"]
    by_name = {r["NAME"]: _v(**r) for r in rows}
    assert by_name["Brown Equipment Rental"] == (
        "Brown Equipment Rental",
        "33 Old Bayshore Rd",
        None,
        "Bayshore",
        "CA",
        "94326",
    )
    assert by_name["Nye Properties"] == (
        "Carl Nye",
        "101 N. Main Street",
        None,
        "Bayshore",
        "CA",
        "94326",
    )
    assert by_name["Sult Advertising"][:2] == ("Wayne Sult Advertising", "P.O. Box 783")
    assert by_name["ODI"][3:] == ("Tucson", "AZ", "85751")
    # line 4 a city line with no comma, split at all now
    assert by_name["Chris Markley"] == (
        "Chris Markley",
        "610 W. Bush St.",
        "Apt 201",
        "Middlefield",
        "CA",
        "94482",
    )
    # a city line on line 4 and a country on line 5: as it always read
    assert by_name["Mendoza Mechanical"] == (
        "Mendoza Mechanical",
        "Kevin Mendoza",
        "456 E Bayshore Frwy",
        "Bayshore",
        "CA",
        "94400",
    )


def test_a_city_line_on_line_2_3_or_5_with_line_4_empty():
    assert _v(NAME="P", ADDR1="Pine Co", ADDR2="Springfield, IL 62704") == (
        "Pine Co",
        None,
        None,
        "Springfield",
        "IL",
        "62704",
    )
    assert _v(
        NAME="P",
        ADDR1="Pine Co",
        ADDR2="100 Main St",
        ADDR3="Suite 4",
        ADDR5="Springfield IL 62704-1234",
    ) == ("Pine Co", "100 Main St", "Suite 4", "Springfield", "IL", "62704-1234")
    assert _c(
        NAME="P", ADDR1="P", ADDR2="100 Main St", ADDR3="Springfield IL 62704"
    ) == (
        "100 Main St",
        None,
        "Springfield",
        "IL",
        "62704",
    )


@pytest.mark.parametrize(
    "row",
    [
        # line 4 filled with something else
        dict(ADDR2="100 Main St", ADDR3="Springfield, IL 62704", ADDR4="Rear dock"),
        # not the last line
        dict(ADDR2="100 Main St", ADDR3="Springfield, IL 62704", ADDR5="Attn: AP"),
        # not a strict city line
        dict(ADDR2="100 Main St", ADDR3="Springfield, IL"),
    ],
)
def test_a_city_line_off_line_4_is_read_only_when_it_is_certain(row):
    got = _v(NAME="P", ADDR1="Pine Co", **row)
    assert got[1:3] == (row["ADDR2"], row["ADDR3"])


# ── line 4 split strictly ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "line4, city, state, zipcode",
    [
        ("Ottawa, ON  K1A 0B1", "Ottawa", "ON", "K1A 0B1"),
        ("Halifax NS B3H 1A1", "Halifax", "NS", "B3H 1A1"),
        ("Springfield IL 62704-1234", "Springfield", "IL", "62704-1234"),
        ("Bayshore CA  94326", "Bayshore", "CA", "94326"),
    ],
)
def test_a_line_4_city_line_keeps_its_postal_code_and_zip_plus_4(
    line4, city, state, zipcode
):
    assert _v(NAME="P", ADDR1="Pine Co", ADDR2="1 Main St", ADDR4=line4) == (
        "Pine Co",
        "1 Main St",
        None,
        city,
        state,
        zipcode,
    )


# ── bill-to and ship-to ───────────────────────────────────────────────────


def test_customers_take_the_bill_to_and_the_ship_to():
    row = dict(
        NAME="Pinecrest Club",
        BADDR1="Pinecrest Club",
        BADDR2="2324 County Road 4",
        BADDR3="Boulder, CO  80301",
        SADDR1="Pinecrest Club",
        SADDR2="1 Clubhouse Rd",
        SADDR3="Gate 2",
        SADDR4="Boulder CO 80302",
    )
    assert _c(**row) == ("2324 County Road 4", None, "Boulder", "CO", "80301")
    assert _ship(**row) == ("1 Clubhouse Rd", "Gate 2", "Boulder", "CO", "80302")
    # no ship-to lines: no ship-to, as before
    assert "ship_address1" not in _customer_fields({"NAME": "X", "ADDR2": "1 Main St"})


@pytest.mark.parametrize(
    "first",
    [
        "Rosa Diaz",
        "Diaz, Rosa",
        "ROSA M. DIAZ",
        "Diaz Design, Inc.",
        "Kitchen",
        "R Diaz",
    ],
)
def test_the_name_on_the_first_bill_to_line_is_left_off(first):
    row = dict(
        NAME="Diaz, Rosa:Kitchen",
        COMPANYNAME="Diaz Design Inc",
        PRINTAS="R. Diaz",
        FIRSTNAME="Rosa",
        MIDINIT="M",
        LASTNAME="Diaz",
        BADDR1=first,
        BADDR2="77 Elm Ct",
        BADDR3="Joliet, IL 60431",
    )
    assert _c(**row) == ("77 Elm Ct", None, "Joliet", "IL", "60431")


def test_any_other_bill_to_line_is_kept_in_order():
    # a contact, a title, a misspelled company: kept as written
    assert _c(
        NAME="Blackwell, Edward",
        COMPANYNAME="Wild Garden Restaurant",
        FIRSTNAME="Edward",
        LASTNAME="Blackwell",
        BADDR1="Wild Garden Restaurant",
        BADDR2="Edward Blackwell",
        BADDR3="431 Hampshire Blvd",
        BADDR4="Bayshore CA 94326",
    ) == ("Edward Blackwell", "431 Hampshire Blvd", "Bayshore", "CA", "94326")
    assert _c(
        NAME="Crider, Craig",
        COMPANYNAME="Crider's Ciritters",
        BADDR1="Crider's Critters",
        BADDR2="300 Main Street",
        BADDR3="Bayshore, CA 94326",
    ) == ("Crider's Critters", "300 Main Street", "Bayshore", "CA", "94326")
    # no strict city line: everything stays a street line, nothing made up
    assert _c(
        NAME="Oak Props",
        BADDR1="Oak Props",
        BADDR2="12 Oak St",
        BADDR3="Springfield, IL",
    ) == ("12 Oak St", "Springfield, IL", None, None, None)
    # two city lines to choose between: neither is read, both are kept
    assert _c(
        NAME="Oak Props",
        BADDR1="Oak Props",
        BADDR2="Joliet, IL 60431",
        BADDR3="12 Oak St",
        BADDR4="Springfield, IL 62704",
    ) == ("Joliet, IL 60431", "12 Oak St, Springfield, IL 62704", None, None, None)
    # a reference number shaped like a city line is not one
    assert _c(
        NAME="Kim Lee",
        BADDR1="Kim Lee",
        BADDR2="9 Oak Ave",
        BADDR3="Lockport, IL 60441",
        BADDR4="Customer ID 10442",
    ) == ("9 Oak Ave", "Customer ID 10442", "Lockport", "IL", "60441")


def test_a_job_named_after_its_street_keeps_the_street():
    assert _ship(
        NAME="Lo, Dana:4631 W Indian Trail",
        SADDR1="4631 W Indian Trail",
        SADDR2="Middlefield, CA 98731",
    ) == ("4631 W Indian Trail", None, "Middlefield", "CA", "98731")


def test_a_customer_with_bill_to_lines_takes_them_over_addr():
    assert _c(
        NAME="Oak Props",
        ADDR1="Oak Props",
        ADDR2="1 Old Rd",
        ADDR4="Peoria, IL 61602",
        BADDR1="Oak Props",
        BADDR2="12 Oak St",
        BADDR3="Springfield, IL 62704",
    ) == ("12 Oak St", None, "Springfield", "IL", "62704")
    # blank bill-to lines: the ADDR lines
    assert _c(
        NAME="Oak Props",
        ADDR1="Oak Props",
        ADDR2="1 Old Rd",
        ADDR4="Peoria, IL 61602",
        BADDR1="",
        BADDR2="  ",
    ) == ("1 Old Rd", None, "Peoria", "IL", "61602")


def test_quickbooks_sample_customers_take_their_bill_to_and_ship_to():
    path = Path(__file__).parent / "fixtures" / "sample_qbmac_opening_balances.iif"
    rows = parse_iif(path.read_text(encoding="utf-8", errors="replace"))["CUST"]
    by_name = {r["NAME"]: r for r in rows}
    assert _c(**by_name["Andres, Cristina"]) == (
        "4242 Cypress Hill Rd",
        None,
        "Bayshore",
        "CA",
        "94326",
    )
    assert _c(**by_name["McCale, Ron"])[:3] == ("4589 S. McNalley Rd", None, "Bayshore")
    assert _ship(**by_name["Lee, Laurel:Lee Advertising"]) == (
        "900 Amber Street",
        None,
        "Middlefield",
        "CA",
        "94482",
    )
    assert _ship(**by_name["Golliday Sporting Goods:75 Sunset Rd."]) == (
        "Sporting Goods",
        "75 Sunset Road",
        "Bayshore",
        "CA",
        "94326",
    )


# ── into the database ─────────────────────────────────────────────────────


def test_vendors_and_customers_import_with_the_street_in_the_street(db_session):
    from app.models.contacts import Customer, Vendor
    from app.services.iif_import import import_customers, import_vendors

    got = import_vendors(
        db_session,
        [
            {
                "NAME": "Lakeside Golf Club",
                "ADDR1": "1200 Lakeshore Road",
                "ADDR2": "Springfield, IL  62704",
            }
        ],
    )
    assert got["imported"] == 1
    v = db_session.query(Vendor).filter_by(name="Lakeside Golf Club").one()
    assert (v.company, v.address1, v.city, v.state, v.zip) == (
        None,
        "1200 Lakeshore Road",
        "Springfield",
        "IL",
        "62704",
    )
    got = import_customers(
        db_session,
        [
            {
                "NAME": "Pinecrest Club",
                "BADDR1": "Pinecrest Club",
                "BADDR2": "2324 County Road 4",
                "BADDR3": "Ottawa, ON K1A 0B1",
                "SADDR1": "1 Clubhouse Rd",
                "SADDR2": "Boulder, CO 80302",
            }
        ],
    )
    assert got["imported"] == 1
    c = db_session.query(Customer).filter_by(name="Pinecrest Club").one()
    assert (c.bill_address1, c.bill_city, c.bill_state, c.bill_zip) == (
        "2324 County Road 4",
        "Ottawa",
        "ON",
        "K1A 0B1",
    )
    assert (c.ship_address1, c.ship_city, c.ship_zip) == (
        "1 Clubhouse Rd",
        "Boulder",
        "80302",
    )
