"""The Bank Rule form's amount boxes say the app's own sentence (2.33.0 RC).

Amount from and Amount to were number boxes with min="0" and step="0.01",
so a minus (-25) or a figure finer than a cent (25.005) was stopped by the
browser's own bubble ("Value must be greater than or equal to 0", "Enter a
valid value") before SlowBooks Pro's sentence was ever shown; in the desktop
app's window Save did nothing visible. They are now the app's amount box
(class "money": the calculator tape and the decimal-point preference) with
no browser limits of their own. The server refuses such a figure with its
sentence, and the form shows that sentence under the boxes, tied to them,
on the box it is about, with the keyboard on it and the form left open as
typed. The sentences come from the server alone: the probe below feeds the
form the server's real 422 answers, so the two cannot drift.

The billing schedule's PO value and milestone amount boxes, also new in the
2.33.0 line, had the same browser limits and lose them the same way."""

import json
import re
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "app/static/js"
RULES_JS = (JS / "bank_rules.js").read_text(encoding="utf-8")
SCHEDULE_JS = (JS / "billing_schedule.js").read_text(encoding="utf-8")
ROUTE = (ROOT / "app/routes/bank_rules.py").read_text(encoding="utf-8")


def _input(src, marker):
    at = src.index(marker)
    return src[src.rindex("<input", 0, at) : src.index(">", at) + 1]


@pytest.mark.parametrize("box", ["bank-rule-amount-min", "bank-rule-amount-max"])
def test_the_amount_boxes_are_the_apps_amount_box_without_browser_limits(box):
    tag = _input(RULES_JS, f'id="{box}"')
    assert 'class="money" type="number" step="any"' in tag
    assert "min=" not in tag and "max=" not in tag and 'step="0.01"' not in tag
    assert 'aria-describedby="bank-rule-amount-hint bank-rule-amount-error"' in tag
    assert 'oninput="BankRulesPage.clearAmountProblem()"' in tag


def test_the_sentence_has_its_own_place_said_to_a_screen_reader():
    tag = re.search(r'<div id="bank-rule-amount-error"[^>]*>', RULES_JS).group(0)
    assert 'role="alert"' in tag and " hidden" in tag
    # under the three amount fields, before the category account
    at = RULES_JS.index('id="bank-rule-amount-error"')
    assert RULES_JS.index('id="bank-rule-direction"') < at
    assert at < RULES_JS.index("<label>Category Account</label>")


def test_the_order_sentence_starts_as_the_form_expects():
    # the form knows the Amount-from-above-Amount-to refusal by its start
    lead = re.search(r'AMOUNT_ORDER_LEAD: "([^"]+)"', RULES_JS).group(1)
    assert lead == "The rule's Amount from ("
    assert f'detail=f"{lead}' in ROUTE


def _refusal(client, form):
    body = {"name": "Corner Cafe", "pattern": "CORNER CAFE"}
    for key, value in form.items():
        body[key] = value or None
    r = client.post("/api/bank-rules", json=body)
    assert r.status_code == 422, r.text
    return {"status": 422, "body": r.json()}


CASES = [
    ({"amount_min": "-25", "amount_max": ""}, "bank-rule-amount-min"),
    ({"amount_min": "", "amount_max": "25.005"}, "bank-rule-amount-max"),
    ({"amount_min": "30", "amount_max": "20"}, "bank-rule-amount-min"),
]


# the probe runs on node; where node is not installed (the macOS test
# machine) this one skips, as the suite's other node-backed tests do (#1450)
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_form_shows_the_servers_sentence_on_the_box_it_is_about(client):
    cases = [{"form": form, "response": _refusal(client, form)} for form, _ in CASES]
    out = subprocess.run(
        [
            "node",
            str(ROOT / "tests/js/bank_rule_amount_box_probe.js"),
            json.dumps(cases),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    said = []
    for (form, box), case, seen in zip(CASES, cases, got):
        detail = case["response"]["body"]["detail"]
        sentence = (
            detail
            if isinstance(detail, str)
            else " ".join(d["message"] for d in detail)
        )
        said.append(sentence)
        # the server's sentence, word for word, in its place and in the toast
        assert seen["error"] == {"text": sentence, "hidden": False}
        assert seen["toasts"] == [[sentence, "error"]]
        # the box it is about is marked and has the keyboard
        assert seen["invalid"] == [box]
        assert seen["focused"] == box
        # the figure went to the server as typed; the form stays open as typed
        assert seen["posted"][0][2]["amount_min"] == (form["amount_min"] or None)
        assert seen["posted"][0][2]["amount_max"] == (form["amount_max"] or None)
        assert seen["closed"] is False
        assert seen["values"] == [form["amount_min"], form["amount_max"]]
        assert seen["cleared"] == {"text": "", "hidden": True, "invalid": []}
    assert said == [
        "A rule's amount is entered without a minus sign; pick Money out under "
        "Direction for money leaving the account.",
        "A rule's amount is in whole cents; 25.005 isn't.",
        "The rule's Amount from (30.00) is more than its Amount to (20.00), so it "
        "would match nothing; swap them or clear one.",
    ]
    # nothing was saved
    assert client.get("/api/bank-rules").json() == []


def test_blank_boxes_and_one_figure_in_both_save_as_before(client):
    r = client.post(
        "/api/bank-rules",
        json={"name": "A", "pattern": "A", "amount_min": None, "amount_max": None},
    )
    assert r.status_code in (200, 201), r.text
    assert r.json()["amount_min"] is None and r.json()["amount_max"] is None
    r = client.post(
        "/api/bank-rules",
        json={"name": "B", "pattern": "B", "amount_min": "25", "amount_max": "25"},
    )
    assert r.status_code in (200, 201), r.text
    made = r.json()
    # an edit that leaves the amounts alone keeps them
    r = client.put(f"/api/bank-rules/{made['id']}", json={"name": "B2"})
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["amount_min"]) == Decimal(r.json()["amount_max"]) == 25


@pytest.mark.parametrize("marker", ['class="bs-amt money"', 'id="bs-total"'])
def test_the_billing_schedules_amount_boxes_lose_the_browser_limits(marker):
    tag = _input(SCHEDULE_JS, marker)
    assert 'class="' in tag and "money" in tag
    assert 'type="number" step="any"' in tag
    assert "min=" not in tag
