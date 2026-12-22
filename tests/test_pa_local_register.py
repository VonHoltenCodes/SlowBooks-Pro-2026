"""Pennsylvania's local tax register, as the app carries it (#1691).

The data module is written from the state's own file by
scripts/gen_pa_local_register.py; these tests read the committed module."""

from decimal import Decimal

from app.services import local_tax_register as reg
from app.services.state_tax import pa_local_register_2027 as data


def _rows():
    return [
        dict(zip(data.COLUMNS, ln.split("\t"))) for ln in data.ROWS.splitlines() if ln
    ]


def test_the_register_says_where_it_came_from():
    src = data.SOURCE
    assert (
        src["state"] == "PA"
        and src["year"] == 2027
        and src["effective"] == "2027-01-01"
    )
    assert src["url"].startswith("https://apps.dced.pa.gov/")
    assert len(src["sha256"]) == 64
    assert reg.registers() == [src]


def test_every_line_is_whole_and_every_code_is_a_psd_code_once():
    rows = _rows()
    assert len(rows) == 2617
    # the state lists a borough that lies in two counties once for each
    assert data.SOURCE["rows"] == 2624
    assert all(
        len(ln.split("\t")) == len(data.COLUMNS) for ln in data.ROWS.splitlines()
    )
    codes = [r["psd"] for r in rows]
    assert len(set(codes)) == len(codes)
    assert all(len(c) == 6 and c.isdigit() for c in codes)
    assert codes == sorted(codes)


def test_every_figure_reads_as_a_number_in_range():
    for r in _rows():
        for key in ("nonresident_eit", "municipal_resident_eit", "school_district_eit"):
            assert Decimal("0") <= Decimal(r[key]) < Decimal("10"), (r["psd"], key)
        for key in ("municipal_lst", "school_district_lst"):
            assert Decimal("0") <= Decimal(r[key]) <= Decimal("500"), (r["psd"], key)
        for key in (
            "eit_collector",
            "municipal_lst_collector",
            "school_district_lst_collector",
        ):
            assert r[key] == "" or 0 <= int(r[key]) < len(data.COLLECTORS), (
                r["psd"],
                key,
            )


def test_a_collector_carries_a_name_and_an_address_and_no_phone_or_email():
    assert data.COLLECTOR_COLUMNS == (
        "name",
        "address1",
        "address2",
        "address3",
        "city",
        "state",
        "zip",
        "web",
    )
    for c in data.COLLECTORS:
        assert len(c) == len(data.COLLECTOR_COLUMNS) and c[0]
        assert not any("@" in part for part in c)


def test_lookup_adds_the_school_district_to_the_resident_rate():
    e = reg.lookup("pa", "350901")
    assert e["name"] == "Scranton City" and e["county"] == "Lackawanna"
    # 2.4 municipal + 1 school district; a nonresident pays the municipal 1
    assert e["resident_rate"] == "3.4" and e["nonresident_rate"] == "1"
    # 151 municipal + 5 school district
    assert e["lst_annual"] == "156" and e["municipal_lst_exempt_under"] == "15600"
    assert e["eit_collector"]["name"] and e["eit_collector"]["city"]
    assert e["register"]["year"] == 2027 and e["register"]["effective"] == "2027-01-01"


def test_one_low_income_amount_for_the_form_and_a_flag_when_two_are_listed():
    e = reg.lookup("PA", "350901")
    # the municipality's, where it levies the tax
    assert e["lst_exempt_under"] == e["municipal_lst_exempt_under"] == "15600"
    assert e["lst_exempt_amounts_differ"] is True
    assert e["school_district_lst_exempt_under"] != "15600"
    seen = {"none": 0, "school": 0}
    for line in data.ROWS.splitlines():
        r = dict(zip(data.COLUMNS, line.split("\t")))
        got = reg.lookup("PA", r["psd"])
        if Decimal(r["municipal_lst"]) > 0:
            assert got["lst_exempt_under"] == r["municipal_lst_exempt_under"]
        elif Decimal(r["school_district_lst"]) > 0:
            assert got["lst_exempt_under"] == r["school_district_lst_exempt_under"]
            assert got["lst_exempt_amounts_differ"] is False
            seen["school"] += 1
        else:
            assert got["lst_exempt_under"] is None and got["lst_annual"] == "0"
            seen["none"] += 1
    assert seen["none"] and seen["school"]


def test_a_municipality_in_two_school_districts_has_a_code_for_each():
    found = reg.search("PA", "pittsburgh city")
    assert [(e["code"], e["school_district"]) for e in found] == [
        ("700102", "Pittsburgh S D"),
        ("730105", "Baldwin-Whitehall S D"),
    ]
    assert found[0]["resident_rate"] == "3" and found[1]["resident_rate"] == "1.5"


def test_a_borough_in_two_counties_is_listed_once_with_both():
    e = reg.lookup("PA", "110912")
    assert e["county"] == "Blair / Cambria"


def test_search_by_code_by_words_and_nothing_for_nothing():
    assert [e["code"] for e in reg.search("PA", "010201")] == ["010201"]
    assert all(e["code"].startswith("0102") for e in reg.search("PA", "0102"))
    # names that start with the text come first
    names = [e["name"] for e in reg.search("PA", "adams")]
    assert names[0].startswith("Adams")
    # every word must be found, in the name, the county or the school
    # district: the state has an Adams Township in Butler County and a
    # Butler Township in Adams County, and these words fit both
    hits = reg.search("PA", "adams twp butler")
    assert [(e["name"], e["county"]) for e in hits] == [
        ("Adams Twp", "Butler"),
        ("Butler Twp", "Adams"),
    ]
    assert reg.search("PA", "") == [] and reg.search("PA", "   ") == []
    assert reg.search("PA", "no such place anywhere") == []
    assert len(reg.search("PA", "twp", limit=10)) == 10


def test_a_state_or_a_code_the_app_has_no_register_for():
    assert reg.lookup("OH", "010201") is None and reg.search("OH", "adams") == []
    assert reg.lookup("PA", "999999") is None
    # a year the app has no register for answers from the newest it has
    assert reg.lookup("PA", "010201", year=2031)["register"]["year"] == 2027
