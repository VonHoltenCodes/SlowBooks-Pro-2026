"""Opening another company's engine while the company list has changed.

database.company_engine opens a company's engine under
_company_engines_lock. Opening it reads the company list
(served_companies.listed), and a list that changed since it was last read
gives up the engines of the companies taken off it
(database.drop_company_engines), which takes the same lock. With a plain
Lock the thread waited on itself for ever: on Server Edition, the first
request to a company not yet open after a company was taken off the list
hung, and every later request to an unopened company waited behind it. In
the suite it showed as a Windows worker killed at its 120 s limit in
test_token_company_wording_1296, whenever an earlier test on the same worker
had left a company in the cached list that the next test's list did not
have.
"""

import threading

import app.database as db_module
from app.services import served_companies
from tests.switchboard_clock import BACKSTOP
from tests.test_served_companies import served  # noqa: F401  (the fixture)


def _open_in_a_thread(filename):
    """company_engine(filename) on a thread of its own, so a deadlock fails
    this test instead of hanging the worker; (finished, engine or error)."""
    got = {}

    def run():
        try:
            got["engine"] = db_module.company_engine(filename)
        except Exception as exc:  # what it raised is the answer
            got["error"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(BACKSTOP)
    if worker.is_alive():
        # the thread holds the lock for ever: give the rest of the run a
        # lock of its own, so the fixture's teardown is not stuck behind it
        db_module._company_engines_lock = threading.RLock()
        return False, got
    return True, got


def test_a_company_taken_off_the_list_does_not_hang_the_next_open(served):  # noqa: F811
    # The list as an earlier read left it: one company more than the
    # manifest has now, and a stamp that is not the manifest's.
    served_companies._manifest_cache.update(
        stamp=("an earlier list", 0, 0),
        rows=[
            {"file": "alpha.db", "name": "Alpha Hardware"},
            {"file": "bravo.db", "name": "Bravo Food Pantry"},
            {"file": "charlie.db", "name": "Gone Since"},
        ],
    )
    finished, got = _open_in_a_thread("bravo.db")
    assert finished, "opening bravo.db waited on its own lock"
    assert "error" not in got, got
    assert db_module.company_engine_is_open("bravo.db")
    # the company taken off the list is not kept, and the list is read anew
    assert [r["file"] for r in served_companies.listed()] == ["alpha.db", "bravo.db"]


def test_the_engine_of_the_company_taken_off_is_given_up_on_that_open(
    served,  # noqa: F811
):
    served_companies._manifest_cache.update(
        stamp=("an earlier list", 0, 0),
        rows=[
            {"file": "alpha.db", "name": "Alpha Hardware"},
            {"file": "charlie.db", "name": "Gone Since"},
        ],
    )
    db_module._company_engines["charlie.db"] = gone = _Engine()
    finished, got = _open_in_a_thread("bravo.db")
    assert finished, "opening bravo.db waited on its own lock"
    assert "error" not in got, got
    assert gone.disposed
    assert "charlie.db" not in db_module._company_engines
    assert db_module.company_engine_is_open("bravo.db")


class _Engine:
    disposed = False

    def dispose(self):
        self.disposed = True
