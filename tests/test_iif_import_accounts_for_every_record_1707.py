"""Import from IIF accounts for every record Validate counted (#1707): the
result said "Accounts 8 imported" for a file of 10, and nothing about the two
already in the chart. The page's words are in
tests/js/imports_say_what_happened_1707.test.cjs."""

import io
from pathlib import Path

SAMPLE = (
    Path(__file__).parent / "fixtures" / "sample_qbmac_opening_balances.iif"
).read_bytes()

LISTS = (
    "!CLASS\tNAME\n"
    "CLASS\tNorth\n"
    "!ACCNT\tNAME\tACCNTTYPE\n"
    "ACCNT\tChecking\tBANK\n"
    "ACCNT\tHarbor Savings\tBANK\n"
    "ACCNT\tEstimates\tNONPOSTING\n"
    "!CUST\tNAME\n"
    "CUST\tPine Ridge Tutoring\n"
    "CUST\tPine Ridge Tutoring:Spring term\n"
    "!VEND\tNAME\n"
    "VEND\tHarbor Paper Supply\n"
    "!INVITEM\tNAME\tINVITEMTYPE\tACCNT\n"
    "INVITEM\tTutoring hour\tSERV\tService Income\n"
    "!TRNS\tTRNSTYPE\tDATE\tACCNT\tNAME\tAMOUNT\tDOCNUM\n"
    "!SPL\tTRNSTYPE\tDATE\tACCNT\tNAME\tAMOUNT\tDOCNUM\n"
    "!ENDTRNS\n"
    "TRNS\tINVOICE\t05/02/2026\tAccounts Receivable\tPine Ridge Tutoring\t50.00\tT-1\n"
    "SPL\tINVOICE\t05/02/2026\tService Income\t\t-50.00\tT-1\n"
    "ENDTRNS\n"
    "TRNS\tCREDIT MEMO\t05/03/2026\tAccounts Receivable\tPine Ridge Tutoring\t-5.00\tT-2\n"
    "SPL\tCREDIT MEMO\t05/03/2026\tService Income\t\t5.00\tT-2\n"
    "ENDTRNS\n"
    "TRNS\tPAYMENT\t05/04/2026\tUndeposited Funds\tNobody Here\t10.00\tT-3\n"
    "SPL\tPAYMENT\t05/04/2026\tAccounts Receivable\tNobody Here\t-10.00\tT-3\n"
    "ENDTRNS\n"
).encode()


def _post(client, path, content):
    r = client.post(path, files={"file": ("lists.iif", io.BytesIO(content))})
    assert r.status_code == 200, r.text
    return r.json()


def _both(client, content):
    """(what Validate counted, what the import says became of each)."""
    counted = _post(client, "/api/iif/validate", content)["record_counts"]
    done = _post(client, "/api/iif/import", content)
    records = done["records"]
    assert {k: v["in_file"] for k, v in records.items()} == counted
    for kind, r in records.items():
        parts = r["imported"] + r["already_here"] + r["skipped"] + r["failed"]
        assert parts == r["in_file"], (kind, r)
    return done


def test_every_record_of_every_kind_is_accounted_for(client, seed_accounts):
    first = _both(client, LISTS)
    accounts = first["records"]["ACCNT"]
    # Checking is the seeded chart's; Estimates is no ledger account here
    assert accounts == {
        "in_file": 3,
        "imported": 1,
        "already_here": 1,
        "skipped": 1,
        "failed": 0,
    }
    assert any("Estimates" in w and "were skipped" in w for w in first["warnings"])
    assert first["records"]["TRNS"] == {
        "in_file": 3,
        "imported": 1,
        "already_here": 0,
        "skipped": 1,
        "failed": 1,
    }

    again = _both(client, LISTS)
    for kind in ("CLASS", "CUST", "VEND", "INVITEM"):
        r = again["records"][kind]
        assert (r["imported"], r["already_here"]) == (0, r["in_file"]), kind
    assert again["records"]["ACCNT"]["already_here"] == 2


def test_the_sample_file_is_accounted_for(client, seed_accounts):
    done = _both(client, SAMPLE)
    r = done["records"]["ACCNT"]
    assert r["imported"] == done["accounts"] and r["already_here"] > 0
