"""A QuickBooks Online import's notes say what will happen at the dry run and
what happened after the import (#1707): "it will be created as a sub-account"
stood in the result of an import that had created it."""

import re

from app.services.two_tense import TwoTense, as_done, as_planned
from tests import test_qbo_ap_aging_713 as payables
from tests import test_qbo_export_open_invoices as receivables

BEFORE = re.compile(
    r"\bwill\b(?! not show)|\b(is|are) (created|made)\b|\bcomes? across\b|lands there"
)


def _both(client, files):
    dry = client.post("/api/migration/qbo_export/dry-run", files=files()).json()
    assert dry["ok"] is True, dry["errors"]
    done = client.post("/api/migration/qbo_export/import", files=files())
    assert done.status_code == 200, done.text
    done = done.json()
    assert done["ok"] is True, done["errors"]
    return dry["warnings"], done["warnings"]


def test_the_open_invoices_notes(client, db_session, seed_accounts):
    dry, done = _both(client, receivables._files)
    planned = [w for w in dry if BEFORE.search(w)]
    assert any("no second receivable account is made; they come" in w for w in planned)
    assert len(done) == len(dry)
    assert [w for w in done if BEFORE.search(w)] == []
    assert any(
        "so the Journal posted to it and no second receivable account was made; "
        "they came across" in w
        for w in done
    ), done

    # a second upload: skipped, which the import says once it has skipped them
    dry, done = _both(client, receivables._files)
    assert any("journals are already in the books" in w for w in dry), dry
    assert any("and were skipped, not imported twice" in w for w in done), done
    assert [w for w in done if BEFORE.search(w)] == []


def test_the_open_bills_notes(client, db_session, seed_accounts):
    dry, done = _both(client, payables._files)
    assert any("no second payable account is made" in w for w in dry), dry
    assert any("no second payable account was made" in w for w in done), done
    assert [w for w in done if BEFORE.search(w)] == []


def test_a_refused_import_keeps_the_words_of_the_dry_run(client, seed_accounts):
    # nothing was written, so nothing "was created"
    aging = (receivables.FIXTURES / receivables.AGING).read_text()
    files = receivables._files(aging_text=aging.replace("08/20/2026", "someday"))
    data = client.post("/api/migration/qbo_export/import", files=files).json()
    assert data["ok"] is False and data["errors"], data
    assert not any("came across" in w or "was made" in w for w in data["warnings"])


def test_a_note_carries_both_sentences():
    note = TwoTense("it will be made", "it was made")
    assert note == "it will be made"
    assert as_done([note, "plain"]) == ["it was made", "plain"]
    assert as_planned(as_done([note])) == ["it will be made"]
