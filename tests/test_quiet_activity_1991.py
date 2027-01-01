"""Automatic updates (#1991): "quiet" means nobody is working.

Someone typing in a long form, an employee in the portal, a customer on
the pay page and a print sheet being drawn are all someone working. The
server's own background work (the day's schedules, the hourly and weekly
checks) counts as in flight while it runs. And a night the server was
never quiet in is written down when it is noted, so a restart does not
lose it.
"""

import asyncio
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import (
    auto_update,
    auto_update_server,
    email_oauth_keepalive,
    quiet_meter,
    scheduler,
    stripe_invoicing_schedule,
)
from tests.test_auto_update_server_1991 import RUNNING, _World
from tests.test_auto_update_setting_1991 import _signed_in

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _fresh():
    quiet_meter.reset()
    yield
    quiet_meter.reset()


# ---------------------------------------------------------------------------
# The portal, the pay page and a print sheet
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path, counted",
    [
        ("/portal/", True),
        ("/portal/abc/profile", True),
        ("/pay/abc", True),
        ("/print/abc", True),
        ("/api/payments/stripe/create-checkout-session", True),
        # not a person at this server
        ("/api/payments/stripe/webhook", False),
        ("/api/stripe/webhook", False),
        ("/api/mercury/webhook", False),
        ("/api/auth/login", False),
        ("/api/auth/status", False),
        ("/static/js/app.js", False),
        ("/", False),
        ("/health", False),
        ("/openapi.json", False),
        ("/portalx", False),
    ],
)
def test_which_requests_with_no_sign_in_are_someone_working(path, counted):
    quiet_meter.reset(started=0.0)
    quiet_meter.touch_public(path)
    assert (quiet_meter._last_activity is not None) is counted


@pytest.mark.parametrize("path", ["/portal/nobody", "/pay/nothing", "/print/nothing"])
def test_the_gate_tells_the_meter_about_them(client, path):
    quiet_meter.reset(started=0.0)
    TestClient(app).get(path)
    assert quiet_meter._last_activity is not None
    assert quiet_meter.in_flight() == 0


def test_the_sign_in_screen_is_still_not_activity(client):
    quiet_meter.reset(started=0.0)
    anonymous = TestClient(app)
    anonymous.get("/api/auth/status")
    anonymous.get("/")
    assert quiet_meter._last_activity is None


# ---------------------------------------------------------------------------
# Someone at the screen
# ---------------------------------------------------------------------------


def test_the_page_says_someone_is_at_the_screen(client):
    quiet_meter.reset(started=0.0)
    r = client.get("/api/system/activity")
    assert r.status_code == 200 and r.json() == {"noted": True}
    assert quiet_meter._last_activity is not None
    assert quiet_meter.in_flight() == 0


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_every_role_at_the_screen_counts(client, db_session, role):
    person = _signed_in(db_session, role)
    quiet_meter.reset(started=0.0)
    assert person.get("/api/system/activity").status_code == 200
    assert quiet_meter._last_activity is not None


def test_nobody_signed_in_is_nobody_at_the_screen(client):
    quiet_meter.reset(started=0.0)
    anonymous = TestClient(app)
    r = anonymous.get("/api/system/activity", headers={"Authorization": "Bearer none"})
    assert r.status_code == 401
    assert quiet_meter._last_activity is None


def test_a_program_asking_is_not_someone_at_the_screen(client):
    r = client.post(
        "/api/tokens", json={"label": f"t-{secrets.token_hex(3)}", "role": "readonly"}
    )
    assert r.status_code == 201, r.text
    token = TestClient(app)
    token.headers["Authorization"] = f"Bearer {r.json()['token']}"
    quiet_meter.reset(started=0.0)
    token.get("/api/system/activity")
    assert quiet_meter._last_activity is None


def test_it_is_one_read_that_changes_nothing_and_is_in_no_pack():
    import re

    from app.services import api_packs

    paths = app.openapi()["paths"]
    assert sorted(paths["/api/system/activity"]) == ["get"]
    assert any(
        re.match(pattern, "/api/system/activity")
        for pattern in api_packs.NEVER_IN_A_PACK
    )


def test_the_page_sends_it_on_input_at_most_every_five_minutes():
    text = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    body = text[text.index("const AtTheScreen = {") :]
    body = body[: body.index("\n};\n")]
    assert "EVERY_MS: 5 * 60 * 1000" in body
    assert "'/api/system/activity'" in body
    assert "document.visibilityState !== 'visible'" in body
    for event in ("'keydown'", "'pointerdown'"):
        assert event in body
    # started once the page knows someone is signed in
    assert "AtTheScreen.start()" in text


# ---------------------------------------------------------------------------
# The server's own background work
# ---------------------------------------------------------------------------


def test_work_under_way_is_in_flight():
    assert quiet_meter.in_flight() == 0
    with quiet_meter.working():
        assert quiet_meter.in_flight() == 1
        assert not auto_update.is_quiet(quiet_meter.in_flight(), 10**6)
    assert quiet_meter.in_flight() == 0
    with pytest.raises(RuntimeError):
        with quiet_meter.working():
            raise RuntimeError
    assert quiet_meter.in_flight() == 0


class _Done(Exception):
    pass


def test_the_days_schedules_are_in_flight_while_they_run():
    seen = []

    async def run(func, *args):
        seen.append(quiet_meter.in_flight())
        return None

    async def stop(seconds):
        raise _Done

    with pytest.raises(_Done):
        asyncio.run(scheduler.keep_entering(sleep=stop, to_thread=run))
    assert seen == [1]
    assert quiet_meter.in_flight() == 0


def test_the_weekly_email_refresh_is_in_flight_while_it_runs():
    seen = []
    naps = []

    async def run(func, *args):
        seen.append(quiet_meter.in_flight())
        return 0

    async def nap(seconds):
        naps.append(seconds)
        if len(naps) > 1:
            raise _Done

    with pytest.raises(_Done):
        asyncio.run(
            email_oauth_keepalive.keep_signed_in(sleep=nap, to_thread=run, jitter=0)
        )
    assert seen == [1]
    assert quiet_meter.in_flight() == 0


def test_the_hourly_stripe_check_is_in_flight_while_it_runs(monkeypatch):
    seen = []

    def run_once():
        seen.append(quiet_meter.in_flight())

    naps = []

    async def nap(seconds):
        naps.append(seconds)
        if len(naps) > 1:
            raise _Done

    monkeypatch.setattr(stripe_invoicing_schedule, "run_once", run_once)
    monkeypatch.setattr(stripe_invoicing_schedule.asyncio, "sleep", nap)
    with pytest.raises(_Done):
        asyncio.run(stripe_invoicing_schedule._keep_checking())
    assert seen == [1]
    assert quiet_meter.in_flight() == 0


# ---------------------------------------------------------------------------
# A busy night is written down when it is noted
# ---------------------------------------------------------------------------


def _restarted(world):
    """The same server after a restart: nothing kept in memory."""
    world.night = auto_update_server.Nightly(
        world.install,
        clock=world.utc,
        local_clock=lambda: world.local,
        monotonic=lambda: world.mono,
        meter=world.meter,
        fetch=world.fetch,
        fetch_file=world.steps.fetch_file,
        check=world.check,
        backups=world.backups,
        handoff=world.handoff,
        make_private=world.make_private,
        audit=world.audit,
        running=RUNNING,
    )


@pytest.fixture
def world(tmp_path):
    w = _World(tmp_path)
    w.on()
    w.seen(4)
    return w


def test_a_busy_night_is_in_the_record_at_once(world):
    world.meter.since = 10.0
    assert world.tick() == "busy"
    assert world.state()["busy_night"] == "2027-01-11"


def test_a_restart_after_a_busy_night_still_counts_it(world):
    world.meter.since = 10.0
    assert world.tick() == "busy"
    _restarted(world)
    world.later(hours=4)  # the window is over
    assert world.tick() == "outside"
    state = world.state()
    assert state["busy_nights"] == 1 and state["busy_night"] == ""


def test_a_server_down_until_the_next_nights_window_still_counts_it(world):
    world.meter.since = 10.0
    assert world.tick() == "busy"
    _restarted(world)
    world.later(hours=24)  # never ticked outside the window in between
    assert world.tick() == "busy"
    state = world.state()
    assert state["busy_nights"] == 1
    assert state["busy_night"] == "2027-01-12"


def test_a_night_that_ended_in_an_install_is_not_a_busy_one(world):
    world.meter.since = 10.0
    assert world.tick() == "busy"
    world.later(minutes=20)
    world.meter.since = 5000.0
    assert world.tick() == "handed-over"
    state = world.state()
    assert state["busy_night"] == "" and state["busy_nights"] == 0
