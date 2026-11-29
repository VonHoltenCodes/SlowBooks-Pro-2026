"""A QuickBooks Desktop list row's address lines are read by what they say,
not by their position.

QuickBooks keeps up to five free address lines on a vendor (ADDR1-5) and a
customer's bill-to and ship-to (BADDR1-5, SADDR1-5), and companies fill them
in every which way: name first or street first, the city line on line 2 or
line 4, an "Attn:" line after it, a country line, a postal code on a line of
its own. Read by position, a street-first vendor's street became its
company, its city line its street, and a two-word postal code ("K1A 0B1")
was split. Every name and address below is made up."""

import pytest

from app.services.iif_import import (
    _address,
    _city_line,
    _customer_fields,
)


def test_street_first():
    a = _address(
        {
            "NAME": "Lakeside Golf Club",
            "ADDR1": "1200 Lakeshore Road",
            "ADDR2": '"Springfield, IL  62704"',
        }
    )
    assert a == {
        "street1": "1200 Lakeshore Road",
        "street2": None,
        "city": "Springfield",
        "state": "IL",
        "zip": "62704",
        "country": "US",
    }


def test_name_first_is_left_off():
    a = _address(
        {
            "NAME": "Acme Supply",
            "ADDR1": "Acme Supply",
            "ADDR2": "P.O. Box 2000",
            "ADDR3": "Dayton, OH 45401-2000",
        }
    )
    assert (a["street1"], a["city"], a["state"], a["zip"]) == (
        "P.O. Box 2000",
        "Dayton",
        "OH",
        "45401-2000",
    )


def test_two_street_lines_and_a_country_line():
    a = _address(
        {
            "NAME": "Northwind Traders",
            "ADDR1": "Accounts Payable",
            "ADDR2": "275 Pine Road, Suite 103",
            "ADDR3": "Halifax, NS  B3H 0A1",
            "ADDR4": "Canada",
        }
    )
    assert a["street1"] == "Accounts Payable"
    assert a["street2"] == "275 Pine Road, Suite 103"
    assert (a["city"], a["state"], a["zip"], a["country"]) == (
        "Halifax",
        "NS",
        "B3H 0A1",
        "CA",
    )


def test_a_postal_code_without_its_space():
    ca = _address({"NAME": "Y", "ADDR1": "Ottawa ON k1a0b1"})
    assert (ca["city"], ca["state"], ca["zip"]) == ("Ottawa", "ON", "K1A 0B1")


def test_a_line_that_is_not_an_address_stays_a_street_line():
    a = _address({"NAME": "Corner Gas", "ADDR1": "CornerGas"})
    assert a == {
        "street1": "CornerGas",
        "street2": None,
        "city": None,
        "state": None,
        "zip": None,
        "country": None,
    }


def test_the_city_line_reader_keeps_a_postal_code_whole():
    assert _city_line("Springfield, IL 62704") == (
        "Springfield",
        "IL",
        "62704",
    )
    assert _city_line("Ottawa, ON  K1A 0B1") == ("Ottawa", "ON", "K1A 0B1")


def _b(name, *lines):
    row = {"NAME": name}
    row.update({f"BADDR{i}": ln for i, ln in enumerate(lines, 1)})
    return _address(row, "BADDR")


def test_a_state_or_province_spelled_out():
    a = _b(
        "Pat Morgan",
        "Pat Morgan",
        "9100 Elm St, Bldg L, Suite 77",
        "Albany, New York, 12207",
    )
    assert (a["street1"], a["city"], a["state"], a["zip"], a["country"]) == (
        "9100 Elm St, Bldg L, Suite 77",
        "Albany",
        "NY",
        "12207",
        "US",
    )
    a = _b("Chris Lee", "Chris Lee", "89 Brook Drive", "Richmond Hill Ontario L4S2A3")
    assert (a["city"], a["state"], a["zip"]) == ("Richmond Hill", "ON", "L4S 2A3")
    a = _b("Bay Diner", "Bay Diner", "100 Bay St", "Tampa FL 33602")
    assert (a["city"], a["state"], a["zip"]) == ("Tampa", "FL", "33602")


def test_an_attention_line_after_the_city_line():
    a = _b(
        "Harbor Law Group",
        "Harbor Law Group",
        "350 Main St, 25th Floor",
        "Buffalo, New York 14202",
        "Attn: Dana Fox",
    )
    assert a == {
        "street1": "350 Main St, 25th Floor",
        "street2": "Attn: Dana Fox",
        "city": "Buffalo",
        "state": "NY",
        "zip": "14202",
        "country": "US",
    }


def test_the_name_in_full_or_with_someone_to_attend_is_the_name():
    # the list name short ("... Holdings"), the address line in full
    a = _b(
        "Riverbend Development Holdings",
        "Riverbend Development Holdings Inc.",
        "500 River Rd, Suite 7",
        "Austin, TX  78701",
    )
    assert (a["street1"], a["street2"]) == ("500 River Rd, Suite 7", None)
    a = _b(
        "Stone Law Firm",
        "Stone Law Firm - Jordan Reyes",
        "7481 Oak Ave, Suite 202",
        "Denver, CO  80202",
    )
    assert (a["street1"], a["street2"]) == (
        "7481 Oak Ave, Suite 202",
        "Attn: Jordan Reyes",
    )
    a = _b(
        "Quill Legal",
        "Quill Legal Attn Sam Patel",
        "500 King St W, Suite 300",
        "Seattle, Washington, 98101",
    )
    assert a["street2"] == "Attn: Sam Patel"
    # only the name, or the name and an attention: no address to speak of
    assert not any(_b("Rentals", "Rentals").values())
    assert _b("Birch Law", "Birch Law", "Attn:  Kim Wu")["street1"] == "Attn:  Kim Wu"


def test_another_country_and_its_postal_code_on_a_line_of_its_own():
    a = _b(
        "Coral Partners Inc",
        "Coral Partners Inc.",
        "Cedar Court, Ground Floor",
        "Harbor Business Park",
        "Wildey, St Michael, Barbados",
        "BB14006",
    )
    assert a == {
        "street1": "Cedar Court, Ground Floor",
        "street2": "Harbor Business Park",
        "city": "Wildey",
        "state": "St Michael",
        "zip": "BB14006",
        "country": "BB",
    }


def test_customers_take_the_bill_to_and_the_ship_to():
    f = _customer_fields(
        {
            "NAME": "Pinecrest Club",
            "BADDR1": "Pinecrest Club",
            "BADDR2": "2324 County Road 4",
            "BADDR3": "Boulder, CO  80301",
            "SADDR1": "Pinecrest Club",
            "SADDR2": "1 Clubhouse Rd",
            "SADDR3": "Boulder, CO  80302",
        }
    )
    assert (f["bill_address1"], f["bill_city"], f["bill_zip"], f["bill_country"]) == (
        "2324 County Road 4",
        "Boulder",
        "80301",
        "US",
    )
    assert (f["ship_address1"], f["ship_zip"], f["ship_country"]) == (
        "1 Clubhouse Rd",
        "80302",
        "US",
    )
    # an older file's ADDR lines are still the bill-to
    f = _customer_fields(
        {"NAME": "X", "ADDR1": "1 Main St", "ADDR2": "Springfield, IL 62704"}
    )
    assert (f["bill_address1"], f["bill_city"]) == ("1 Main St", "Springfield")
    assert "ship_address1" not in f


def test_vendors_import_with_the_street_in_the_street(db_session):
    from app.models.contacts import Vendor
    from app.services.iif_import import import_vendors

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


# ── rows the import always read, and SlowBooks' own export ────────────────


def _v(**row):
    from app.services.iif_import import _vendor_fields

    f = _vendor_fields(row)
    return f["company"], f["address1"], f["address2"], f["city"], f["state"], f["zip"]


def test_a_vendor_row_with_no_company_column_takes_its_first_line_as_the_company():
    # SlowBooks' own export and older files carry no COMPANYNAME: the first
    # line is the company, as the import always read it
    assert _v(
        NAME="Bob's",
        ADDR1="Robert Smith Plumbing Inc",
        ADDR2="12 Elm St",
        ADDR4="Joliet, IL 60435",
    ) == ("Robert Smith Plumbing Inc", "12 Elm St", None, "Joliet", "IL", "60435")
    assert _v(NAME="Pine Co", ADDR1="Pine Co")[0] == "Pine Co"
    # a company named with a number, the city line further down
    assert _v(
        NAME="Gym", ADDR1="24 Hour Fitness", ADDR2="", ADDR3="", ADDR4="Joliet, IL"
    ) == ("24 Hour Fitness", None, None, "Joliet", "IL", None)
    # street-first: the city line straight after the street
    assert _v(NAME="Lake", ADDR1="1200 Lakeshore Road", ADDR2="Springfield, IL 62704")[
        :2
    ] == (None, "1200 Lakeshore Road")
    # a file that has the column takes the company from it
    assert _v(NAME="Pine Co", COMPANYNAME="Pine Supply LLC", ADDR1="Pine Co")[:2] == (
        "Pine Supply LLC",
        None,
    )


def test_a_blank_company_name_takes_the_first_line_as_the_company():
    # QuickBooks Desktop always writes the COMPANYNAME column; a vendor
    # whose Company field is blank has it empty, and its first line is
    # still the company, not the street
    assert _v(
        NAME="Bob's",
        COMPANYNAME="",
        ADDR1="Robert Smith Plumbing Inc",
        ADDR2="12 Elm St",
        ADDR4="Joliet, IL 60435",
    ) == ("Robert Smith Plumbing Inc", "12 Elm St", None, "Joliet", "IL", "60435")
    assert _v(
        NAME="Lake",
        COMPANYNAME="",
        ADDR1="1200 Lakeshore Road",
        ADDR2="Springfield, IL 62704",
    )[:2] == (None, "1200 Lakeshore Road")


def test_quickbooks_sample_vendors_keep_their_company():
    from pathlib import Path

    from app.services.iif_import import _vendor_fields, parse_iif

    path = Path(__file__).parent / "fixtures" / "sample_qbmac_opening_balances.iif"
    rows = parse_iif(path.read_text(encoding="utf-8", errors="replace"))["VEND"]
    by_name = {r["NAME"]: _vendor_fields(r) for r in rows}
    for name, company, street in [
        ("Brown Equipment Rental", "Brown Equipment Rental", "33 Old Bayshore Rd"),
        ("Nye Properties", "Carl Nye", "101 N. Main Street"),
        ("Sult Advertising", "Wayne Sult Advertising", "P.O. Box 783"),
    ]:
        f = by_name[name]
        assert (f["company"], f["address1"]) == (company, street), name


def test_a_city_line_with_no_zip_or_a_city_alone_on_line_4():
    a = _address(
        {"NAME": "X", "ADDR1": "X", "ADDR2": "1 Pier Rd", "ADDR4": "Astoria, OR"}
    )
    assert (a["street1"], a["street2"], a["city"], a["state"], a["zip"]) == (
        "1 Pier Rd",
        None,
        "Astoria",
        "OR",
        None,
    )
    a = _address({"NAME": "X", "ADDR2": "1 Pier Rd", "ADDR4": "Springfield"})
    assert (a["street1"], a["street2"], a["city"], a["state"]) == (
        "1 Pier Rd",
        None,
        "Springfield",
        None,
    )
    a = _address({"NAME": "X", "ADDR1": "1 Pier Rd", "ADDR2": "Santa Fe, New Mexico"})
    assert (a["street1"], a["city"], a["state"], a["country"]) == (
        "1 Pier Rd",
        "Santa Fe",
        "NM",
        "US",
    )
    # an attention line on line 4 is not a city
    a = _address({"NAME": "X", "ADDR2": "1 Pier Rd", "ADDR4": "Attn Kim Wu"})
    assert (a["street2"], a["city"]) == ("Attn Kim Wu", None)


def test_territories_and_military_addresses():
    for line, want in [
        ("San Juan, PR 00901", ("San Juan", "PR", "00901")),
        ("Hagatna, GU 96910", ("Hagatna", "GU", "96910")),
        ("St Thomas, Virgin Islands 00802", ("St Thomas", "VI", "00802")),
        ("Pago Pago, AS 96799", ("Pago Pago", "AS", "96799")),
        ("Saipan, MP 96950", ("Saipan", "MP", "96950")),
        ("APO, AE 09012", ("APO", "AE", "09012")),
        ("FPO AP 96601-1234", ("FPO", "AP", "96601-1234")),
        ("Miami, AA 34001", ("Miami", "AA", "34001")),
    ]:
        a = _address({"NAME": "X", "ADDR1": "Unit 2050 Box 4190", "ADDR2": line})
        assert (a["city"], a["state"], a["zip"]) == want, line
        assert (a["street1"], a["country"]) == ("Unit 2050 Box 4190", "US")


def test_a_first_line_that_only_starts_with_the_name_makes_up_no_attention_line():
    a = _b(
        "Smith Plumbing",
        "Smith Plumbing & Heating Inc",
        "12 Elm St",
        "Joliet, IL 60435",
    )
    assert (a["street1"], a["street2"]) == ("12 Elm St", None)
    # the name never ends inside a word
    a = _b("Ace", "Acetylene Supply Co", "12 Elm St", "Joliet, IL 60435")
    assert (a["street1"], a["street2"]) == ("Acetylene Supply Co", "12 Elm St")
    assert _v(NAME="Ace", ADDR1="Acetylene Supply Co", ADDR2="12 Elm St")[:2] == (
        "Acetylene Supply Co",
        "12 Elm St",
    )
    # someone to attend only after a separator or the word itself
    assert _b("Birch Law", "Birch Law - attn Kim Wu", "1 Elm St")["street2"] == (
        "Attn: Kim Wu"
    )
    assert _b("Birch Law", "Birch Law: Kim Wu", "1 Elm St")["street2"] == (
        "Attn: Kim Wu"
    )
    assert _b("Birch Law", "Birch Law, c/o Kim Wu", "1 Elm St")["street2"] == (
        "Attn: Kim Wu"
    )
    assert _b("Ace", "Ace-Hi Supply", "1 Elm St")["street2"] is None


def test_a_person_customers_first_and_last_name_is_the_name_line():
    base = {"NAME": "Smith, John", "FIRSTNAME": "John", "LASTNAME": "Smith"}
    for first_line, extra in [
        ("John Smith", {}),
        ("John Q Smith", {"MIDINIT": "Q"}),
        ("John Q. Smith", {"MIDINIT": "Q"}),
        ("Mr. John Smith", {"SALUTATION": "Mr."}),
        ("Dr. John Q. Smith", {"SALUTATION": "Dr.", "MIDINIT": "Q"}),
    ]:
        f = _customer_fields(
            {
                **base,
                **extra,
                "BADDR1": first_line,
                "BADDR2": "12 Elm St",
                "BADDR3": "Joliet, IL 60435",
            }
        )
        assert (f["bill_address1"], f["bill_address2"]) == (
            "12 Elm St",
            None,
        ), first_line


def test_a_sub_customers_parent_on_its_first_bill_to_line_is_the_name():
    # QuickBooks' own export puts the parent's name on a sub-customer's
    # first bill-to line
    f = _customer_fields(
        {
            "NAME": "Golliday Sporting Goods:155 Wilks Blvd.",
            "COMPANYNAME": "",
            "BADDR1": "Golliday Sporting Goods",
            "BADDR2": "370 Easy Steet",
            "BADDR3": "Middlefield, CA 94482",
        }
    )
    assert (f["bill_address1"], f["bill_address2"], f["bill_city"]) == (
        "370 Easy Steet",
        None,
        "Middlefield",
    )
    f = _customer_fields(
        {
            "NAME": "McCale, Ron:Residential",
            "BADDR1": "Mccale, Ron",
            "BADDR2": "4589 S. McNalley Rd",
            "BADDR3": "Bayshore, CA 94482",
        }
    )
    assert (f["bill_address1"], f["bill_address2"]) == ("4589 S. McNalley Rd", None)


def test_a_state_and_zip_with_no_city():
    # SlowBooks Pro writes "OR 97000" for a contact with a state and ZIP
    # but no city
    assert _city_line("OR 97000") == (None, "OR", "97000")
    assert _v(
        NAME="NoCity", ADDR1="NoCity Co", ADDR2="1 Broadway", ADDR4="OR 97000"
    ) == (
        "NoCity Co",
        "1 Broadway",
        None,
        None,
        "OR",
        "97000",
    )
    f = _customer_fields(
        {"NAME": "NoCity", "BADDR1": "1 Broadway", "BADDR2": "OR 97000"}
    )
    assert (f["bill_address1"], f["bill_city"], f["bill_state"], f["bill_zip"]) == (
        "1 Broadway",
        None,
        "OR",
        "97000",
    )
    # a two-letter word that is no state stays on the street
    a = _address({"NAME": "X", "ADDR1": "1 Main St", "ADDR2": "XY 12345"})
    assert (a["street2"], a["state"]) == ("XY 12345", None)


def test_a_country_only_after_a_comma_or_on_its_own_line():
    a = _address({"NAME": "X", "ADDR1": "88 Jamaica"})
    assert (a["street1"], a["city"], a["country"]) == ("88 Jamaica", None, None)
    a = _address({"NAME": "X", "ADDR1": "88, Jamaica"})
    assert (a["street1"], a["city"], a["country"]) == ("88, Jamaica", None, None)
    a = _address({"NAME": "X", "ADDR1": "1 Bay St", "ADDR2": "Kingston, Jamaica"})
    assert (a["street1"], a["city"], a["country"]) == ("1 Bay St", "Kingston", "JM")
    a = _address(
        {"NAME": "X", "ADDR1": "1 Bay St", "ADDR2": "Kingston", "ADDR3": "Jamaica"}
    )
    assert a["country"] == "JM"


@pytest.mark.parametrize(
    "city_line",
    ["Joliet, IL 60435", "Joliet, IL 60435-1234", "Astoria, OR", "Springfield", ""],
)
@pytest.mark.parametrize(
    "street1, street2", [("12 Elm St", ""), ("12 Elm St", "Suite 4"), ("", "")]
)
def test_a_row_laid_out_as_the_import_always_read_it_reads_the_same(
    city_line, street1, street2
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
    city, _, rest = city_line.partition(", ")
    state, _, zipcode = rest.partition(" ")
    want = (
        street1 or None,
        street2 or None,
        city or None,
        state or None,
        zipcode or None,
    )
    assert _v(**row) == ("Pine Supply LLC",) + want
    f = _customer_fields({**row, "COMPANYNAME": ""})
    assert (
        f["bill_address1"],
        f["bill_address2"],
        f["bill_city"],
        f["bill_state"],
        f["bill_zip"],
    ) == want


def _export(client, kind):
    from app.services.iif_import import parse_iif

    r = client.get(f"/api/iif/export/{kind}")
    assert r.status_code == 200, r.text
    return parse_iif(r.content.decode("cp1252"))


VENDORS = [
    dict(name="Bob's", company="Robert Smith Plumbing Inc", zip="60435"),
    dict(name="Pine Co", company=None, zip="60435"),
    dict(name="Gym", company="24 Hour Fitness", zip=None),
    dict(name="Ace", company="Acetylene Supply Co", zip=None),
]


def test_vendors_exported_and_imported_again_come_back_the_same(
    client, db_session, seed_accounts
):
    from app.models.contacts import Vendor
    from app.services.iif_import import import_vendors

    for v in VENDORS:
        db_session.add(
            Vendor(
                **v,
                address1="12 Elm St",
                address2="Suite 4",
                city="Joliet",
                state="IL",
                is_active=True,
            )
        )
    db_session.commit()
    rows = _export(client, "vendors")["VEND"]
    db_session.query(Vendor).delete()
    db_session.commit()
    assert import_vendors(db_session, rows)["imported"] == len(VENDORS)
    for v in VENDORS:
        got = db_session.query(Vendor).filter_by(name=v["name"]).one()
        assert (
            got.company,
            got.address1,
            got.address2,
            got.city,
            got.state,
            got.zip,
        ) == (
            v["company"] or v["name"],  # ADDR1 carries the name when no company
            "12 Elm St",
            "Suite 4",
            "Joliet",
            "IL",
            v["zip"],
        ), v[
            "name"
        ]


CUSTOMERS = [
    dict(name="John Smith", company=None, bill_zip="60435"),
    dict(name="Oak Props", company="Oak Properties LLC", bill_zip=None),
    dict(name="Mary Ann Lee", company=None, bill_zip=None),
]


def test_customers_exported_and_imported_again_come_back_the_same(
    client, db_session, seed_accounts
):
    from app.models.contacts import Customer
    from app.services.iif_import import import_customers

    for c in CUSTOMERS:
        db_session.add(
            Customer(
                **c,
                bill_address1="12 Elm St",
                bill_city="Joliet",
                bill_state="IL",
                is_active=True,
            )
        )
    db_session.commit()
    rows = _export(client, "customers")["CUST"]
    db_session.query(Customer).delete()
    db_session.commit()
    assert import_customers(db_session, rows)["imported"] == len(CUSTOMERS)
    for c in CUSTOMERS:
        got = db_session.query(Customer).filter_by(name=c["name"]).one()
        assert (
            got.company,
            got.bill_address1,
            got.bill_address2,
            got.bill_city,
            got.bill_state,
            got.bill_zip,
        ) == (c["company"], "12 Elm St", None, "Joliet", "IL", c["bill_zip"]), c["name"]


def test_a_state_and_zip_with_no_city_exported_and_imported_again(
    client, db_session, seed_accounts
):
    from app.models.contacts import Customer, Vendor
    from app.services.iif_import import import_customers, import_vendors

    db_session.add(
        Vendor(name="NoCity", address1="1 Broadway", state="OR", zip="97000")
    )
    db_session.add(
        Customer(
            name="NoCity", bill_address1="1 Broadway", bill_state="OR", bill_zip="97000"
        )
    )
    db_session.commit()
    vend = _export(client, "vendors")["VEND"]
    cust = _export(client, "customers")["CUST"]
    db_session.query(Vendor).delete()
    db_session.query(Customer).delete()
    db_session.commit()
    assert import_vendors(db_session, vend)["imported"] == 1
    assert import_customers(db_session, cust)["imported"] == 1
    v = db_session.query(Vendor).filter_by(name="NoCity").one()
    assert (v.address1, v.address2, v.city, v.state, v.zip) == (
        "1 Broadway",
        None,
        None,
        "OR",
        "97000",
    )
    c = db_session.query(Customer).filter_by(name="NoCity").one()
    assert (
        c.bill_address1,
        c.bill_address2,
        c.bill_city,
        c.bill_state,
        c.bill_zip,
    ) == ("1 Broadway", None, None, "OR", "97000")


def _c(**row):
    f = _customer_fields(row)
    return (
        f["bill_address1"],
        f["bill_address2"],
        f["bill_city"],
        f["bill_state"],
        f["bill_zip"],
    )


def test_the_name_line_comes_off_once():
    # the first line is taken as the company or who the bill goes to; the
    # next line is part of the address even when it starts with the name
    assert _v(
        NAME="Lindqvist & Partners",
        COMPANYNAME="",
        FIRSTNAME="Dana",
        LASTNAME="Lindqvist",
        ADDR1="Lindqvist & Partners",
        ADDR2="Dana Lindqvist, Attorney",
        ADDR3="P.O. Box 2836",
        ADDR4="Middlefield CA 94482",
    ) == (
        "Lindqvist & Partners",
        "Dana Lindqvist, Attorney",
        "P.O. Box 2836",
        "Middlefield",
        "CA",
        "94482",
    )
    assert _v(
        NAME="Westfield",
        ADDR1="Westfield Group",
        ADDR2="Westfield Mall Suite 4",
        ADDR4="Springfield, IL 62704",
    )[:2] == ("Westfield Group", "Westfield Mall Suite 4")
    # an older customer file (ADDR1-5): the contact under the company stays
    assert _c(
        NAME="Tilly's Toy Barn",
        COMPANYNAME="Tilly's Toy Barn",
        FIRSTNAME="Tilly",
        LASTNAME="Marsh",
        ADDR1="Tilly's Toy Barn",
        ADDR2="Tilly Marsh",
        ADDR3="1060 Dear Dr.",
        ADDR4="Ken, CA 94423",
    ) == ("Tilly Marsh", "1060 Dear Dr.", "Ken", "CA", "94423")
    for row, street in [
        (dict(NAME="Riverside", ADDR1="Riverside", ADDR2="Riverside Plaza"), None),
        (dict(NAME="3M", COMPANYNAME="3M Company", ADDR1="3M Company"), "3M Center"),
        (dict(NAME="Oak Park:Smith", ADDR1="Oak Park"), "Oak Park Ave 12"),
        (dict(NAME="Maple St:Unit 5", ADDR1="Unit 5"), "Unit 5 Rear"),
        (
            dict(NAME="Smith, John", FIRSTNAME="John", LASTNAME="Smith"),
            "John Smith Building",
        ),
    ]:
        row.setdefault("ADDR1", "John Smith")
        row.setdefault("ADDR2", street)
        row["ADDR4"] = "Springfield, IL 62704"
        assert _c(**row)[0] == row["ADDR2"], row["NAME"]


def test_a_job_named_after_its_street_keeps_the_street():
    row = dict(NAME="Okafor, Ben:6856 Ocean View", FIRSTNAME="Ben", LASTNAME="Okafor")
    assert _c(
        **row, ADDR1="Ben Okafor", ADDR2="6856 Ocean View", ADDR3="Bayshore CA 94326"
    ) == ("6856 Ocean View", None, "Bayshore", "CA", "94326")
    assert _c(**row, BADDR1="6856 Ocean View", BADDR2="Bayshore CA 94326")[0] == (
        "6856 Ocean View"
    )


def test_a_blank_first_line_is_no_owner_line():
    city = "Springfield, IL 62704"
    assert _c(NAME="Acme", ADDR1="", ADDR2="100 Main St", ADDR3="", ADDR4=city) == (
        "100 Main St",
        None,
        "Springfield",
        "IL",
        "62704",
    )
    assert _c(NAME="Acme", ADDR1="", ADDR2="100 Main St", ADDR4="Springfield")[:3] == (
        "100 Main St",
        None,
        "Springfield",
    )
    assert _c(NAME="Acme", ADDR2="100 Main St", ADDR3="Suite 5", ADDR4=city)[:2] == (
        "100 Main St",
        "Suite 5",
    )
    assert _v(NAME="Acme", ADDR1="", ADDR2="100 Main St", ADDR4=city)[:2] == (
        None,
        "100 Main St",
    )


@pytest.mark.parametrize(
    "line, want",
    [
        ("Boston, MA 2108", ("Boston", "MA", "2108")),
        ("Washington, D.C. 20001", ("Washington", "DC", "20001")),
        ("Washington, D.C.", ("Washington", "DC", None)),
        ("Springfield, Ill. 62704", ("Springfield", "Ill.", "62704")),
        ("Springfield, IL 627041234", ("Springfield", "IL", "627041234")),
        ("Springfield, Ilinois 62704", ("Springfield", "Ilinois", "62704")),
        ("Mexico City, CDMX 06600", ("Mexico City", "CDMX", "06600")),
        ("Springfield, IL 6270", ("Springfield", "IL", "6270")),
        ("Astoria, 97103", ("Astoria", None, "97103")),
        # still the street
        ("Main Plaza, Suite 1200", (None, None, None)),
        ("Smith, J.", (None, None, None)),
    ],
)
def test_a_city_line_on_line_4_the_readers_pass_over_splits_as_it_always_did(
    line, want
):
    got = _c(NAME="Acme", ADDR1="Acme", ADDR2="100 Main St", ADDR4=line)
    assert got[2:] == want
    assert got[1] == (None if want[0] else line)
    v = _v(NAME="Acme", ADDR1="Acme Supply", ADDR2="100 Main St", ADDR4=line)
    assert v[3:] == want


def test_a_city_on_line_4_with_a_note_on_line_5():
    assert _c(
        NAME="Acme",
        ADDR1="Acme",
        ADDR2="100 Main St",
        ADDR4="Springfield",
        ADDR5="Attn Bob",
    ) == ("100 Main St", "Attn Bob", "Springfield", None, None)
    assert _c(
        NAME="Acme",
        ADDR1="Acme",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL",
        ADDR5="Attn: Bob",
    ) == ("100 Main St", "Attn: Bob", "Springfield", "IL", None)
    assert _v(
        NAME="Acme",
        ADDR1="Acme Supply",
        ADDR2="100 Main St",
        ADDR4="Springfield",
        ADDR5="(555) 555-0100",
    )[1:5] == ("100 Main St", "(555) 555-0100", "Springfield", None)


def test_a_vendor_whose_street_starts_with_its_company_and_a_city_with_no_state(
    client, db_session, seed_accounts
):
    from app.models.contacts import Customer, Vendor
    from app.services.iif_import import import_customers, import_vendors

    db_session.add(
        Vendor(
            name="3M",
            company="3M Company",
            address1="3M Center",
            city="St Paul",
            state="MN",
            zip="55144",
        )
    )
    db_session.add(
        Customer(
            name="No State",
            bill_address1="5 Elm Rd",
            bill_city="Astoria",
            bill_zip="97103",
        )
    )
    db_session.commit()
    vend = _export(client, "vendors")["VEND"]
    cust = _export(client, "customers")["CUST"]
    db_session.query(Vendor).delete()
    db_session.query(Customer).delete()
    db_session.commit()
    assert import_vendors(db_session, vend)["imported"] == 1
    assert import_customers(db_session, cust)["imported"] == 1
    v = db_session.query(Vendor).filter_by(name="3M").one()
    assert (v.company, v.address1, v.city, v.state, v.zip) == (
        "3M Company",
        "3M Center",
        "St Paul",
        "MN",
        "55144",
    )
    c = db_session.query(Customer).filter_by(name="No State").one()
    assert (c.bill_address1, c.bill_city, c.bill_state, c.bill_zip) == (
        "5 Elm Rd",
        "Astoria",
        None,
        "97103",
    )


def test_line_4_city_with_no_zip_and_any_line_after_it():
    # the import always split ADDR4: "City, ST" or a city alone there is the
    # city line whatever follows it, not only an Attn or phone note
    assert _v(
        NAME="Acme",
        ADDR1="Acme Supply",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL",
        ADDR5="Ship via UPS",
    ) == ("Acme Supply", "100 Main St", "Ship via UPS", "Springfield", "IL", None)
    assert _v(
        NAME="Acme",
        ADDR1="Acme",
        ADDR2="100 Main St",
        ADDR4="Springfield, Illinois",
        ADDR5="orders@acme.example",
    )[3:5] == ("Springfield", "IL")
    assert _v(
        NAME="Acme",
        ADDR1="Acme Supply",
        ADDR2="PO Box 9",
        ADDR4="Springfield",
        ADDR5="Mon-Fri 8-5",
    ) == ("Acme Supply", "PO Box 9", "Mon-Fri 8-5", "Springfield", None, None)
    assert _v(
        NAME="Acme",
        ADDR1="Acme",
        ADDR4="Springfield, IL",
        ADDR5="100 Main St",
    ) == ("Acme", "100 Main St", None, "Springfield", "IL", None)
    assert _c(NAME="Acme", ADDR1="Acme", ADDR4="Springfield", ADDR5="PO Box 1234") == (
        "PO Box 1234",
        None,
        "Springfield",
        None,
        None,
    )
    # "U.S." is a country line
    f = _customer_fields(
        dict(
            NAME="Acme",
            ADDR1="Acme",
            ADDR2="100 Main St",
            ADDR4="Springfield, IL",
            ADDR5="U.S.",
        )
    )
    assert (f["bill_address2"], f["bill_city"], f["bill_state"]) == (
        None,
        "Springfield",
        "IL",
    )
    assert f["bill_country"] == "US"


@pytest.mark.parametrize(
    "note",
    ["Lockbox, 60690", "Acct, 44556", "Store ID 55012", "Customer ID, 55012"],
)
def test_a_note_under_the_line_4_city_line_is_not_the_city(note):
    # line 4 is read first, as the import always read it
    assert _v(
        NAME="Acme",
        ADDR1="Acme Supply",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
        ADDR5=note,
    ) == ("Acme Supply", "100 Main St", note, "Springfield", "IL", "62704")
    assert _c(
        NAME="Acme",
        ADDR1="Acme",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
        ADDR5=note,
    ) == ("100 Main St", note, "Springfield", "IL", "62704")


@pytest.mark.parametrize(
    "line, city, state, zipcode, country",
    [
        ("Springfield, IL 62704 USA", "Springfield", "IL", "62704", "US"),
        ("Springfield, IL 62704, USA", "Springfield", "IL", "62704", "US"),
        ("Springfield, IL 62704 U.S.A.", "Springfield", "IL", "62704", "US"),
        ("Springfield, IL 62704-1234 USA", "Springfield", "IL", "62704-1234", "US"),
        ("Springfield, IL 62704 1234", "Springfield", "IL", "62704-1234", "US"),
        ("Toronto, ON M5E 1E5 Canada", "Toronto", "ON", "M5E 1E5", "CA"),
    ],
)
def test_a_city_line_with_its_country_or_a_split_zip_plus_4(
    line, city, state, zipcode, country
):
    a = _address({"NAME": "Acme", "ADDR1": "Acme", "ADDR2": "1 Main St", "ADDR4": line})
    assert a == {
        "street1": "1 Main St",
        "street2": None,
        "city": city,
        "state": state,
        "zip": zipcode,
        "country": country,
    }


def test_a_city_and_state_named_ca_keeps_its_state():
    # "CA" after a city with no ZIP is California, not a country
    a = _address(
        {"NAME": "Acme", "ADDR1": "Acme", "ADDR2": "1 Main St", "ADDR4": "Fresno, CA"}
    )
    assert (a["city"], a["state"], a["country"]) == ("Fresno", "CA", "US")


def test_a_first_line_ending_in_a_state_and_zip_is_the_company_when_a_city_line_follows():
    # with no company column, ADDR1 is the company as the import always read
    # it: the real city line further down shows it is not the city
    assert _v(
        NAME="Acme",
        ADDR1="Ohio Valley Electric, OH 45601",
        ADDR2="100 Main St",
        ADDR4="Rosemont, IL 60018",
    ) == (
        "Ohio Valley Electric, OH 45601",
        "100 Main St",
        None,
        "Rosemont",
        "IL",
        "60018",
    )
    # a city line on its own on line 1 is still the city
    assert _v(NAME="Acme", ADDR1="Springfield, IL 62704", ADDR2="100 Main St") == (
        None,
        "100 Main St",
        None,
        "Springfield",
        "IL",
        "62704",
    )


# ── review round 5 ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "company, first",
    [
        ("Acme Supply Inc.", "Acme Supply Inc"),
        ("Acme Supply Inc", "Acme Supply, Inc."),
        ("Acme Supply Co", "The Acme Supply Co"),
        ("ABC Plumbing Inc", "A.B.C. Plumbing, Inc."),
    ],
)
def test_the_company_spelled_another_way_on_line_1_is_the_name_line(company, first):
    # the Company field plus a name line that went stale after an edit: the
    # street stays Address 1, and the name line is not kept
    assert _v(
        NAME="ASI",
        COMPANYNAME=company,
        ADDR1=first,
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
    ) == (company, "100 Main St", None, "Springfield", "IL", "62704")


def test_another_name_on_line_1_with_the_company_filled_goes_to_attn():
    assert _v(
        NAME="ASI",
        COMPANYNAME="Acme Supply Co",
        ADDR1="Bob's Plumbing",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
    ) == (
        "Acme Supply Co",
        "100 Main St",
        "Attn: Bob's Plumbing",
        "Springfield",
        "IL",
        "62704",
    )
    assert _v(
        NAME="ASI",
        COMPANYNAME="Acme Supply",
        ADDR1="Remit: Acme Lockbox",
        ADDR2="PO Box 900",
        ADDR4="Springfield, IL 62704",
    )[1:3] == ("PO Box 900", "Attn: Remit: Acme Lockbox")
    # a contact, then the company again: neither is the street
    assert _v(
        NAME="Acme",
        COMPANYNAME="Acme Supply",
        ADDR1="Bob Jones",
        ADDR2="Acme Supply",
        ADDR3="100 Main St",
        ADDR4="Springfield, IL 62704",
    ) == ("Acme Supply", "100 Main St", "Attn: Bob Jones", "Springfield", "IL", "62704")
    # with no street below it, a first line is still the street
    assert _v(
        NAME="Acme",
        COMPANYNAME="Acme Supply",
        ADDR1="One Lakeshore Plaza",
        ADDR2="Springfield, IL 62704",
    ) == ("Acme Supply", "One Lakeshore Plaza", None, "Springfield", "IL", "62704")


@pytest.mark.parametrize(
    "line4, state, note",
    [
        ("Springfield, IL", "IL", "Acct, 44556"),
        ("Springfield, IL", "IL", "Member ID 10234"),
        ("Springfield, IL", "IL", "Store ID 55012"),
        ("Springfield, Illinois", "IL", "Customer ID 55012"),
        ("Springfield, IL", "IL", "Ref PA 19103"),
    ],
)
def test_a_line_4_city_with_no_zip_beats_a_note_below_it(line4, state, note):
    assert _v(
        NAME="Acme",
        ADDR1="Acme Supply",
        ADDR2="100 Main St",
        ADDR4=line4,
        ADDR5=note,
    ) == ("Acme Supply", "100 Main St", note, "Springfield", state, None)
    assert _c(
        NAME="Acme", ADDR1="Acme", ADDR2="100 Main St", ADDR4=line4, ADDR5=note
    ) == (
        "100 Main St",
        note,
        "Springfield",
        state,
        None,
    )


def test_a_line_4_city_with_no_zip_beats_a_note_above_it():
    assert _c(
        NAME="Acme",
        ADDR1="Acme",
        ADDR2="PO Box 4",
        ADDR3="Lockbox, 60690",
        ADDR4="Springfield, IL",
    ) == ("PO Box 4", "Lockbox, 60690", "Springfield", "IL", None)


def test_a_country_or_a_name_alone_on_baddr_does_not_hide_the_addr_address():
    row = dict(
        NAME="Acme", ADDR1="Acme", ADDR2="100 Main St", ADDR4="Springfield, IL 62704"
    )
    f = _customer_fields({**row, "BADDR5": "USA"})
    assert _c(**row, BADDR5="USA") == (
        "100 Main St",
        None,
        "Springfield",
        "IL",
        "62704",
    )
    assert f["bill_country"] == "US"
    assert _c(**row, BADDR1="Bob Jones") == (
        "100 Main St",
        None,
        "Springfield",
        "IL",
        "62704",
    )
    # with an address on both, ADDR is the bill-to, as the import always read
    # it (#1273 review): nothing the old import stored is dropped
    assert _c(
        **row,
        BADDR1="Acme",
        BADDR2="1 Bill St",
        BADDR4="Joliet, IL 60431",
    ) == ("100 Main St", None, "Springfield", "IL", "62704")
    # and BADDR with a street and no city line, with no ADDR address, is kept
    assert _c(NAME="Acme", BADDR1="Acme", BADDR2="1 Bill St") == (
        "1 Bill St",
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    "line, expected",
    [
        ("Springfield, IL 62704  1234", ("Springfield", "IL", "62704-1234")),
        ("Springfield, IL  62704 - 1234", ("Springfield", "IL", "62704-1234")),
        ("Springfield, IL 62704-", ("Springfield", "IL", "62704")),
        ("Toronto, ON  M5E  1E5", ("Toronto", "ON", "M5E 1E5")),
        ("Springfield, IL\t62704", ("Springfield", "IL", "62704")),
    ],
)
def test_a_city_line_with_odd_spacing_in_its_zip(line, expected):
    assert _city_line(line) == expected
    assert (
        _c(NAME="Acme", ADDR1="Acme", ADDR2="100 Main St", ADDR4=line)[2:] == expected
    )


def test_a_city_and_zip_with_no_comma_on_line_4():
    assert _c(
        NAME="Acme", ADDR1="Acme", ADDR2="100 Main St", ADDR4="Springfield 62704"
    ) == (
        "100 Main St",
        None,
        "Springfield",
        None,
        "62704",
    )
    assert _v(
        NAME="Acme", ADDR1="Acme Supply", ADDR2="100 Main St", ADDR4="Springfield 62704"
    )[3:] == ("Springfield", None, "62704")
    # a box number is not a city
    assert (
        _c(NAME="Acme", ADDR1="Acme", ADDR2="100 Main St", ADDR4="Box 62704")[2] is None
    )


@pytest.mark.parametrize(
    "line4, city, zipcode, country",
    [
        ("Springfield 62704-1234", "Springfield", "62704-1234", None),
        ("Springfield 62704 - 1234", "Springfield", "62704-1234", None),
        ("Boston 2108", "Boston", "2108", None),
        ("Springfield 627041234", "Springfield", "627041234", None),
        ("Springfield 62704 USA", "Springfield", "62704", "US"),
        ("Springfield 6270", "Springfield", "6270", None),
        ("Toronto M5E 1E5", "Toronto", "M5E 1E5", "CA"),
        ("Toronto M5E1E5", "Toronto", "M5E 1E5", "CA"),
    ],
)
def test_a_city_and_any_zip_with_no_comma_on_line_4(line4, city, zipcode, country):
    # the old import kept a line 4 like these as the city; it is still the
    # city (and its ZIP), never Address 2 (#1273 review)
    assert _v(NAME="Acme", ADDR1="Acme Supply", ADDR2="100 Main St", ADDR4=line4) == (
        "Acme Supply",
        "100 Main St",
        None,
        city,
        None,
        zipcode,
    )
    f = _customer_fields(
        {"NAME": "Acme", "ADDR1": "Acme", "ADDR2": "1 K St", "ADDR4": line4}
    )
    assert (f["bill_address1"], f["bill_address2"], f["bill_city"]) == (
        "1 K St",
        None,
        city,
    )
    assert f["bill_zip"] == zipcode
    assert f.get("bill_country") == country
    # a note below it stays the street's, not the city's
    assert _v(
        NAME="Acme",
        ADDR1="Acme Supply",
        ADDR2="100 Main St",
        ADDR4=line4,
        ADDR5="Attn: AP",
    )[2:4] == ("Attn: AP", city)


@pytest.mark.parametrize("line4", ["Lockbox 60690", "PMB 12345", "Highway 12345"])
def test_a_box_or_route_number_on_line_4_is_not_a_city_and_zip(line4):
    assert _v(NAME="Acme", ADDR1="Acme Supply", ADDR2="100 Main St", ADDR4=line4) == (
        "Acme Supply",
        "100 Main St",
        line4,
        None,
        None,
        None,
    )


def test_a_customer_with_both_address_sets_keeps_the_addr_address():
    # a hand-merged file: the old import read ADDR1-5, and still does
    # whenever they hold an address (#1273 review)
    row = dict(
        NAME="Acme", ADDR1="Acme", ADDR2="100 Main St", ADDR4="Springfield, IL 62704"
    )
    assert _c(**row, BADDR4="Joliet, IL 60431") == (
        "100 Main St",
        None,
        "Springfield",
        "IL",
        "62704",
    )
    assert _c(
        NAME="Acme",
        ADDR1="Acme",
        ADDR2="100 Main St",
        BADDR1="Acme",
        BADDR2="200 Bill St",
    ) == ("100 Main St", None, None, None, None)
    for baddr in (
        ("Acme", "1 Bill St", "Joliet, IL 60431", "Ring bell"),
        ("Acme", "200 Bill St", "Joliet, IL", "Mon-Fri"),
    ):
        extra = {f"BADDR{i}": ln for i, ln in enumerate(baddr, 1)}
        assert _c(**row, **extra)[0] == "100 Main St"
        assert _c(**row, **extra)[2:] == ("Springfield", "IL", "62704")
    # a name alone on ADDR does not hide the BADDR address
    assert _c(
        NAME="Acme",
        ADDR1="Acme",
        BADDR1="Acme",
        BADDR2="1 Bill St",
        BADDR4="Joliet, IL 60431",
    ) == ("1 Bill St", None, "Joliet", "IL", "60431")


@pytest.mark.parametrize(
    "first, company",
    [
        ("Acme Supply Co.", "Acme Supply Company"),
        ("Acme Supply", "Acme Supply Inc"),
        ("Smith & Sons", "Smith and Sons"),
        ("Acme Supply Corp", "Acme Supply Corporation"),
        ("Acme Supply", "Acme Supply & Co"),
        ("ACME", "Acme Supply"),
    ],
)
def test_the_company_spelled_another_way_is_not_an_attn_line(first, company):
    assert _v(
        NAME="Vend1",
        COMPANYNAME=company,
        ADDR1=first,
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
    ) == (company, "100 Main St", None, "Springfield", "IL", "62704")


@pytest.mark.parametrize(
    "first, street", [("Suite 200", "100 Main St"), ("RR 2", "Box 45")]
)
def test_a_unit_line_above_the_street_is_a_street_line_not_attn(first, street):
    assert _v(
        NAME="Vend1",
        COMPANYNAME="Acme Supply",
        ADDR1=first,
        ADDR2=street,
        ADDR4="Springfield, IL 62704",
    ) == ("Acme Supply", street, first, "Springfield", "IL", "62704")


def test_an_attn_first_line_is_not_labeled_attn_twice():
    assert _v(
        NAME="Vend1",
        COMPANYNAME="Acme Supply",
        ADDR1="Attn: Accounts Payable",
        ADDR2="100 Main St",
        ADDR4="Springfield, IL 62704",
    )[1:3] == ("100 Main St", "Attn: Accounts Payable")


def test_the_company_again_under_a_contact_is_left_off():
    # with no street below it
    assert _v(
        NAME="Vend1",
        COMPANYNAME="Acme Supply",
        ADDR1="Bob Jones",
        ADDR2="Acme Supply",
        ADDR4="Springfield, IL 62704",
    ) == ("Acme Supply", "Attn: Bob Jones", None, "Springfield", "IL", "62704")
    # and spelled another way
    assert _v(
        NAME="Vend1",
        COMPANYNAME="Acme Supply",
        ADDR1="Bob Jones",
        ADDR2="Acme Supply Inc",
        ADDR3="100 Main St",
        ADDR4="Springfield, IL 62704",
    ) == ("Acme Supply", "100 Main St", "Attn: Bob Jones", "Springfield", "IL", "62704")
