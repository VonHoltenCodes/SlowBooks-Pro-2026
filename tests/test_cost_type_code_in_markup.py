"""A cost type's code is text someone typed, and the job pages carry it in
their markup: inside an inline handler's argument, in a data attribute and in
an option's value. Each of those is escaped for the place it sits in, and the
server refuses the characters no code needs."""

import re
from pathlib import Path

import pytest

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
