"""#1991, Settings > Users and security > Updates: "Install updates
automatically" in playwright's Chromium on the bakery's books of
tests/test_theme_contrast.py.

Where it is not offered (this test server) the section shows "Not available
here." with the server's one sentence and no control. Where it is offered
(the server's answer is stood in for) it is an unchecked checkbox with its
explanation, a server also shows the hour, Save sends the choice and the
hour and nothing else, and an administrator sees the notice of the last
automatic update until it is dismissed.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

from datetime import datetime, timezone

import pytest

pytest.importorskip("playwright.sync_api")

from app.services import auto_update, auto_update_host  # noqa: E402
from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)


def _updates(page, handled):
    page.click("#settings-tab-security")
    settle(page, handled)
    # The section is shown once two answers are in, one asked after the other.
    # A busy machine can leave a gap between them longer than settle's quiet
    # moment, so the section itself is waited for.
    section = page.locator("#settings-app-updates")
    section.wait_for(state="visible")
    return section


def test_not_available_here_says_why_and_offers_no_control(browser, company, books):
    auto_update_host.forget()
    page, handled = _open_at(browser, company, "#/settings", width=1264, height=900)
    try:
        section = _updates(page, handled)
        assert section.is_visible()
        help_text = page.locator("#auto-update-help").inner_text()
        assert help_text.startswith("Not available here. ")
        assert help_text.endswith("it does not update itself.")
        assert not page.locator("#auto-update-on").is_visible()
        assert not page.locator("#auto-update-hour").is_visible()
        assert not page.locator("#auto-update-save").is_visible()
        # Update now is the installed desktop app's: not shown here either
        assert not page.locator("#install-updates-in-app").is_visible()
    finally:
        page.close()
        auto_update_host.forget()


@pytest.mark.parametrize(
    "kind, mode, heading, hour_shown",
    [
        ("desktop", "at-close", "Install updates automatically", False),
        ("server", "overnight", "Update this server overnight", True),
    ],
)
def test_off_by_default_then_saved_by_its_own_button(
    browser, company, books, tmp_path, monkeypatch, kind, mode, heading, hour_shown
):
    from app.services import auto_update_admin

    install = auto_update_host.Install(
        "desktop", mode, "", auto_update.Places(tmp_path / "SlowBooksPro")
    )
    monkeypatch.setattr(auto_update_host, "_found", install)
    page, handled = _open_at(browser, company, "#/settings", width=1264, height=900)
    try:
        _updates(page, handled)
        box = page.locator("#auto-update-on")
        assert box.is_visible() and not box.is_checked()
        assert page.locator("#auto-update-h").inner_text() == heading
        # one checkbox of that name (the group around it carries the name too)
        assert page.get_by_role("checkbox", name=heading, exact=True).count() == 1
        assert page.locator("#auto-update-hour").is_visible() is hour_shown
        help_text = page.locator("#auto-update-help").inner_text()
        assert "When this is on" in help_text and "3 days" in help_text
        assert help_text.endswith("It is off unless you turn it on here.")

        sent = []
        page.on(
            "request",
            lambda r: r.method == "PUT"
            and r.url.endswith("/api/system/auto-update")
            and sent.append(r.post_data_json),
        )
        box.check()
        if hour_shown:
            page.select_option("#auto-update-hour", "23")
        page.click("#auto-update-save")
        settle(page, handled)
        assert sent == [{"enabled": True, "hour": 23 if hour_shown else 2}]
        assert auto_update.load_settings(install.places.settings)["enabled"] is True
        assert page.locator("#auto-update-on").is_checked()
        # the big Save Settings does not carry it
        assert page.locator("#auto-update [name]").count() == 0
    finally:
        page.close()
    assert auto_update_admin.describe(install, admin=True)["enabled"] is True


def test_the_next_administrator_sees_the_notice_until_dismissed(
    browser, company, books, tmp_path, monkeypatch
):
    install = auto_update_host.Install(
        "desktop", "at-close", "", auto_update.Places(tmp_path / "SlowBooksPro")
    )
    monkeypatch.setattr(auto_update_host, "_found", install)
    state = auto_update.new_state()
    auto_update.set_notice(
        state,
        "failed",
        "99.0.0",
        "Version 99.0.0 was not installed automatically: the installer did not finish.",
        datetime(2027, 1, 4, tzinfo=timezone.utc),
    )
    install.places.home.mkdir(parents=True)
    auto_update.save_state(install.places.state, state)
    page, handled = _open_at(browser, company, "#/", width=1264, height=900)
    try:
        banner = page.locator("#auto-update-banner")
        banner.wait_for(state="visible")
        assert "was not installed automatically" in banner.inner_text()
        link = banner.locator("a")
        assert link.get_attribute("href") == "https://www.slowbookspro.com/#install"
        assert banner.get_attribute("role") == "status"
        page.click("#auto-update-dismiss")
        settle(page, handled)
        assert page.locator("#auto-update-banner").count() == 0
    finally:
        page.close()
    assert auto_update.notice(auto_update.load_state(install.places.state)) is None
