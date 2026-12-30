"""A cost type's code is text someone typed, and the job pages carry it in
their markup: inside an inline handler's argument, in a data attribute and in
an option's value. Each of those is escaped for the place it sits in, and the
server refuses the characters no code needs."""

import re
from pathlib import Path

import pytest

from app.models.job_costing import CostType

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"


@pytest.mark.parametrize("code", ['a"b', "a'b", "a<b", "a>b", "a`b", "a\\b", "a\tb"])
def test_a_code_with_a_quote_or_an_angle_bracket_is_refused(
    client, db_session, seed_accounts, code
):
    r = client.post("/api/cost-types", json={"code": code, "name": "Permits"})
    assert r.status_code == 422, r.text
    assert client.get("/api/cost-types").json() == [] or all(
        t["code"] != code.lower() for t in client.get("/api/cost-types").json()
    )


# macOS writes a typed quote as a typographic one, in the style the person's
# region or settings ask for; the full-width forms are the same characters as
# the refused ones, as an East Asian keyboard types them (#1944)
@pytest.mark.parametrize(
    "mark", list("\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u201f")
)
def test_a_curly_or_low_quote_is_refused_like_a_straight_one(
    client, db_session, seed_accounts, mark
):
    r = client.post("/api/cost-types", json={"code": f"per{mark}mit", "name": "P"})
    assert r.status_code == 422, r.text
    assert "A cost type code cannot hold quotes, <, > or \\\\" in r.text


@pytest.mark.parametrize("mark", list("«»‹›＂＇＜＞＼｀"))
def test_an_angle_quote_or_a_full_width_form_is_refused(
    client, db_session, seed_accounts, mark
):
    r = client.post("/api/cost-types", json={"code": f"per{mark}mit", "name": "P"})
    assert r.status_code == 422, r.text


def test_a_code_already_in_the_file_with_a_curly_quote_still_works(
    client, db_session, seed_accounts, seed_customer
):
    code = "per\u201dmit"
    row = CostType(code=code, name="Permits", sort_order=9)
    db_session.add(row)
    db_session.commit()
    listed = {t["code"]: t for t in client.get("/api/cost-types").json()}
    assert code in listed
    # its name and accounts are still changed, and it is switched off and on
    for change in (
        {"name": "Permits & fees"},
        {"is_active": False},
        {"is_active": True},
    ):
        r = client.put(f"/api/cost-types/{row.id}", json=change)
        assert r.status_code == 200, r.text
        assert r.json()["code"] == code
    # and a cost code is still filed under it
    r = client.post(
        "/api/cost-codes",
        json={"code": "01-900", "name": "City permit", "cost_type": code},
    )
    assert r.status_code == 201, r.text
    assert r.json()["cost_type"] == code


def test_the_code_box_takes_what_is_typed():
    """WebKit's quote substitution and autocorrection both leave a box alone
    when its spelling check is off; nothing else on the page turns them off."""
    src = (JS / "settings.js").read_text(encoding="utf-8")
    box = re.search(r'<input[^>]*id="new-ct-code"[^>]*>', src).group(0)
    assert 'spellcheck="false"' in box
    assert 'autocorrect="off"' in box and 'autocapitalize="off"' in box


def test_an_ordinary_code_is_taken_as_before(client, db_session, seed_accounts):
    r = client.post(
        "/api/cost-types", json={"code": "Permits & Fees", "name": "Permits"}
    )
    assert r.status_code == 201, r.text
    assert r.json()["code"] == "permits_&_fees"


def test_the_jobs_page_escapes_a_tree_key_wherever_it_writes_one():
    src = (JS / "jobs.js").read_text(encoding="utf-8")
    # a key is never dropped between quotes in a handler
    assert not re.search(
        r"\('(?:type:|uncoded:)?\$\{(?:u?key|ty\.cost_type)\}'\)", src
    ), "a tree key is written into an inline handler without keyArg"
    assert "JobsPage.toggle(${JobsPage.keyArg(key)})" in src
    assert "JobsPage.toggleLines(${JobsPage.keyArg(key)})" in src
    assert "JobsPage.jumpTo(${JobsPage.keyArg(`type:${ty.cost_type}`)})" in src
    assert "keyArg(key) {" in src
    assert "escapeHtml(JSON.stringify(String(key)))" in src
    assert 'data-node="${escapeHtml(key)}"' in src
    assert 'data-budget-type="${escapeHtml(t.code)}"' in src
    # and it is found again by a selector that is escaped too
    assert '[data-node="${CSS.escape(key)}"]' in src


@pytest.mark.parametrize("name", ["job_costs.js", "nonprofit.js"])
def test_an_option_value_is_escaped(name):
    src = (JS / name).read_text(encoding="utf-8")
    assert '<option value="${x[valueKey]}"' not in src
    assert '<option value="${escapeHtml(x[valueKey])}"' in src
