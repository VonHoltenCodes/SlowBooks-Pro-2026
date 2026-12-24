"""QA points on the prior-year state tables choice (#1590).

A run made with the tick says the choice once: in the box shown when the
run is made, in the run's view and behind the list's badge. The older
sentence about a neighbouring year's tables ("check against the state's
2027 publications") is not said on top of it for the same state, and still
is where it applied before: a run with no tick that used another year's
tables, such as a December 2025 run. The payroll sentences name the product
"SlowBooks Pro", a direct deposit refusal writes its amount as the rest of
the app does ($1,203.07), and the employee window's sections keep the
Opening YTD buttons' negative margin inside them, so the Bank Accounts
heading is not drawn under that row.
"""

import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.nacha_export import _split_net_pay
from app.services.payroll_service import (
    legacy_tables_note,
    tables_year_note,
    tables_year_refusal,
    wage_base_note,
)
from app.services.state_tax import state_tables_year
from app.models.bank_accounts import DepositType

ROOT = Path(__file__).resolve().parent.parent
CHOICE = (
    "North Dakota figured with its 2026 tables, using its published 2027 figures in "
    "place of the matching 2026 ones (chosen when the run was made): "
    "unemployment wage base $47,800."
)
BARE_NAME = re.compile(r"SlowBooks(?! Pro)")


# --- the older sentence and the choice --------------------------------------
def test_a_chosen_state_is_not_named_again_by_the_older_sentence():
    assert state_tables_year("ND", 2027) == 2026
    assert tables_year_note(2027, ["ND"]) is not None
    assert tables_year_note(2027, ["ND"], {"ND": 2026}) is None
    assert tables_year_note(2027, ["nd"], ["ND"]) is None


def test_the_older_sentence_still_names_a_state_nobody_chose():
    # a December 2025 run: no tick, the neighbouring year's tables
    assert state_tables_year("GA", 2025) == 2026
    note = tables_year_note(2025, ["GA"])
    assert note == (
        "This run is dated 2025. SlowBooks Pro keeps 2025's federal schedules "
        "but not every state's 2025 tables: this run used 2026's tables for "
        "Georgia. Check those figures against the state's 2025 publications "
        "before relying on them."
    )
    # only the chosen state is left out
    assert "Georgia" in tables_year_note(2025, ["GA", "ND"], ["ND"])
    assert "North Dakota" not in tables_year_note(2025, ["GA", "ND"], ["ND"])


def _employee(api, **kw):
    body = {
        "first_name": "Test",
        "last_name": "Worker",
        "pay_type": "hourly",
        "pay_rate": 25,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "ND",
        "residence_state": "ND",
    }
    body.update(kw)
    r = api.post("/api/employees", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _post_run(api, emp_id, pay_date, start, **extra):
    return api.post(
        "/api/payroll",
        json={
            "period_start": start,
            "period_end": pay_date,
            "pay_date": pay_date,
            "stubs": [{"employee_id": emp_id, "hours": 80}],
            **extra,
        },
    )


def _publications(sentences):
    return [s for s in sentences if "publications" in s]


def test_a_ticked_run_says_the_choice_once_everywhere(client):
    emp = _employee(client)
    r = _post_run(
        client, emp["id"], "2027-01-08", "2027-01-01", use_prior_state_tables=True
    )
    assert r.status_code == 201, r.text
    made = r.json()
    # the box shown when the run is made: the choice, not the older sentence
    assert made["tables_choice"] == [CHOICE]
    assert _publications(made["warnings"]) == []
    # the run's view: the choice once (notes), no older sentence (warnings)
    got = client.get(f"/api/payroll/{made['id']}").json()
    assert got["tables_choice"] == [CHOICE]
    assert got["notes"].count(CHOICE) == 1
    assert _publications(got["warnings"]) == []
    assert CHOICE not in got["warnings"]
    # the list: what the badge's title reads
    [listed] = [x for x in client.get("/api/payroll").json() if x["id"] == made["id"]]
    assert listed["tables_choice"] == [CHOICE]
    assert _publications(listed["warnings"]) == []


def test_a_december_2025_run_without_the_tick_still_warns(client):
    emp = _employee(client, work_state="GA", residence_state="GA")
    r = _post_run(client, emp["id"], "2025-12-19", "2025-12-06")
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["tables_choice"] == []
    assert made["prior_state_tables"] is None
    [note] = _publications(made["warnings"])
    assert "2026's tables for Georgia" in note
    got = client.get(f"/api/payroll/{made['id']}").json()
    assert _publications(got["warnings"]) == [note]
    assert got["tables_choice"] == []


# --- the product's name ------------------------------------------------------
def test_the_payroll_sentences_say_slowbooks_pro():
    assert tables_year_refusal(2028).startswith("SlowBooks Pro keeps payroll tables")
    for sentence in (
        tables_year_refusal(2028),
        tables_year_note(2025, ["GA"]),
        legacy_tables_note(2027),
        wage_base_note(2040),
    ):
        assert "SlowBooks Pro" in sentence
        assert not BARE_NAME.search(sentence), sentence


def test_the_opening_balance_sentences_say_slowbooks_pro():
    from datetime import date

    from app.services.payroll_opening import as_of_refusal

    said = as_of_refusal(date(2027, 3, 1), date(2027, 2, 5), 2027)
    assert said.endswith("an opening balance is what was paid before SlowBooks Pro.")
    opening = (ROOT / "app/services/payroll_opening.py").read_text(encoding="utf-8")
    assert "(the day before the first SlowBooks Pro pay run) is required." in opening
    reader = (ROOT / "app/services/payroll_opening_import.py").read_text(
        encoding="utf-8"
    )
    assert '"The file is not the SlowBooks Pro opening-balance template' in reader
    js = (ROOT / "app/static/js/payroll.js").read_text(encoding="utf-8")
    assert "before the first SlowBooks Pro pay run: the" in js
    assert "download>SlowBooks Pro template</a>" in js


# --- the direct deposit refusal's amount -------------------------------------
class _Acct:
    def __init__(self, deposit_type, value, priority):
        self.deposit_type = deposit_type
        self.deposit_value = Decimal(value)
        self.priority = priority


def test_the_unpaid_amount_has_a_thousands_separator():
    with pytest.raises(ValueError) as e:
        _split_net_pay(Decimal("1303.07"), [_Acct(DepositType.FIXED, "100", 1)])
    assert str(e.value).startswith("Direct deposit leaves $1,203.07 of net pay unpaid.")


# --- the employee window's Bank Accounts heading -----------------------------
def test_each_employee_section_keeps_its_buttons_margin_inside():
    js = (ROOT / "app/static/js/employees.js").read_text(encoding="utf-8")
    for sec in ("portal", "everify", "ytd", "opening", "bank", "docs"):
        assert f'<div id="emp-{sec}-section-${{id}}" class="emp-section">' in js
    css = (ROOT / "app/static/css/style.css").read_text(encoding="utf-8")
    # the dialog's button row pulls what follows up by 8px (its sticky
    # ground's margin); the section's padding gives those 8px back
    assert "margin-bottom: -8px;" in css
    assert "#modal-body .emp-section { padding-bottom: 8px; }" in css
