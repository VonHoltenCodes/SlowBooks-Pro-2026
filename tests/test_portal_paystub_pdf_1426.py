"""The employee portal's Download PDF on a pay stub (#1426).

The Pay Stubs page linked each stub to the payroll office's own route,
/api/payroll/{run}/paystub/{stub}, which answers a person signed in to
SlowBooks Pro. An employee in the portal is signed in to the portal, a
separate sign-in, so wherever sign-in is on the download was refused with
{"detail":"Not authenticated"}. The portal now has a download of its own,
behind the same session check as its other pages: an employee gets their
own stubs, the ones the page lists, and any other stub id is not found.
"""

import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.payroll import Employee
from app.models.portal_access import PortalAccess


def _employee(client, first: str) -> dict:
    r = client.post(
        "/api/employees",
        json={
            "first_name": first,
            "last_name": "Stubholder",
            "pay_type": "salary",
            "pay_rate": 62400,
            "pay_frequency": "biweekly",
            "filing_status": "single",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _run(client, employee_ids, pay_date: str, process: bool = True) -> dict:
    r = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-09-13",
            "period_end": "2026-09-26",
            "pay_date": pay_date,
            "stubs": [{"employee_id": i} for i in employee_ids],
        },
    )
    assert r.status_code == 201, r.text
    run = r.json()
    if process:
        assert client.post(f"/api/payroll/{run['id']}/process").status_code == 200
    return run


def _stub_of(run: dict, emp_id: int) -> int:
    return next(s["id"] for s in run["stubs"] if s["employee_id"] == emp_id)


def _portal(client, emp_id: int) -> TestClient:
    """A browser of the employee's own: no SlowBooks Pro sign-in, only the
    portal session the emailed link claims."""
    token = client.post(f"/api/employees/{emp_id}/portal-token").json()["portal_token"]
    browser = TestClient(app)
    assert browser.get(f"/portal/{token}").status_code == 200
    return browser


def _download_links(page: str) -> list[str]:
    return re.findall(r'<a [^>]*href="([^"]+)"[^>]*>Download PDF</a>', page)


@pytest.fixture
def payroll(client, seed_accounts):
    """Two employees on one processed run; the first also on a voided run
    and a draft run, neither of which the portal lists."""
    pat = _employee(client, "Pat")
    lee = _employee(client, "Lee")
    paid = _run(client, [pat["id"], lee["id"]], "2026-10-01")
    voided = _run(client, [pat["id"]], "2026-10-15")
    r = client.post(f"/api/payroll/{voided['id']}/void", params={"confirm": "true"})
    assert r.status_code == 200, r.text
    draft = _run(client, [pat["id"]], "2026-10-29", process=False)
    return {
        "pat": pat,
        "lee": lee,
        "paid": paid,
        "own": _stub_of(paid, pat["id"]),
        "other": _stub_of(paid, lee["id"]),
        "void": _stub_of(voided, pat["id"]),
        "draft": _stub_of(draft, pat["id"]),
    }


@pytest.fixture
def fake_render(monkeypatch):
    """Everything but the native rendering stack, so the authorization tests
    run on any machine; test_the_download_is_a_real_pdf renders for real."""
    from app.services import paystub_pdf

    monkeypatch.setattr(
        paystub_pdf, "render_pdf", lambda html, **kw: b"%PDF-1.7\n" + html.encode()
    )


def test_the_download_link_on_the_page_serves_the_employees_stub(
    client, payroll, fake_render, db_session
):
    browser = _portal(client, payroll["pat"]["id"])
    page = browser.get("/portal/paystubs")
    assert page.status_code == 200
    links = _download_links(page.text)
    # the processed stub only: not the voided run's, not the draft's
    assert links == [f"/portal/paystubs/{payroll['own']}/pdf"]
    assert "/api/" not in page.text

    r = browser.get(links[0])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert "Pay-Stub" in r.headers["content-disposition"]
    assert "Pat" in r.headers["content-disposition"]
    # pay and identity details: never cached, never sent on as a referrer
    assert r.headers["cache-control"] == "no-store, max-age=0"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert b"Pat" in r.content and b"Lee" not in r.content

    # in the portal's access log like every other page
    row = (
        db_session.query(PortalAccess)
        .filter(PortalAccess.path == links[0])
        .order_by(PortalAccess.id.desc())
        .first()
    )
    assert row is not None
    assert row.employee_id == payroll["pat"]["id"] and row.success is True


def test_the_download_is_a_real_pdf(client, payroll):
    """Renders with the native stack; the suite skips it where that is
    missing (tests/conftest.py)."""
    browser = _portal(client, payroll["pat"]["id"])
    r = browser.get(_download_links(browser.get("/portal/paystubs").text)[0])
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")


def test_any_stub_but_the_employees_own_listed_one_is_not_found(
    client, payroll, fake_render, db_session
):
    browser = _portal(client, payroll["pat"]["id"])
    missing = max(payroll["own"], payroll["other"], payroll["void"]) + 1000
    answers = []
    for stub_id in (
        payroll["other"],  # another employee's
        missing,  # no such stub
        payroll["void"],  # on a voided run: not on the page
        payroll["draft"],  # on a draft run: not on the page
        "not-a-number",
        "-1",
    ):
        r = browser.get(f"/portal/paystubs/{stub_id}/pdf")
        answers.append(
            (
                r.status_code,
                r.headers["content-type"],
                r.text,
                r.headers["cache-control"],
            )
        )
    assert answers[0][0] == 404
    assert "application/pdf" not in answers[0][1]
    assert all(a == answers[0] for a in answers), answers
    # the portal's own not-found, as for a page it does not have
    nowhere = browser.get("/portal/paystubs/x/y/z")
    assert (nowhere.status_code, nowhere.text) == (404, answers[0][2])

    # and the other employee's own portal still gets theirs
    lee = _portal(client, payroll["lee"]["id"])
    assert lee.get(f"/portal/paystubs/{payroll['other']}/pdf").status_code == 200
    assert lee.get(f"/portal/paystubs/{payroll['own']}/pdf").status_code == 404


def test_no_portal_session_is_answered_as_on_every_portal_page(client, payroll):
    visitor = TestClient(app)
    page = visitor.get("/portal/paystubs", follow_redirects=False)
    r = visitor.get(f"/portal/paystubs/{payroll['own']}/pdf", follow_redirects=False)
    assert page.status_code == 401
    assert (r.status_code, r.text) == (page.status_code, page.text)
    # a stub id that is not a number gets the same: the session comes first
    r = visitor.get("/portal/paystubs/abc/pdf", follow_redirects=False)
    assert (r.status_code, r.text) == (page.status_code, page.text)


def test_a_closed_portal_closes_the_download_too(
    client, payroll, fake_render, db_session
):
    """Deactivated, expired and rotated: the download answers what the Pay
    Stubs page answers, because both go through the same session check."""
    url = f"/portal/paystubs/{payroll['own']}/pdf"
    emp = db_session.get(Employee, payroll["pat"]["id"])

    def same_as_the_page(browser):
        page = browser.get("/portal/paystubs")
        r = browser.get(url)
        assert page.status_code in (404, 410), page.text
        assert (r.status_code, r.text) == (page.status_code, page.text)
        assert "application/pdf" not in r.headers["content-type"]

    browser = _portal(client, emp.id)
    emp.is_active = False
    db_session.commit()
    same_as_the_page(browser)
    emp.is_active = True
    db_session.commit()

    browser = _portal(client, emp.id)
    emp.portal_token_expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()
    same_as_the_page(browser)

    browser = _portal(client, emp.id)
    emp.portal_token_last_used = datetime.now(timezone.utc) - timedelta(days=91)
    db_session.commit()
    same_as_the_page(browser)

    browser = _portal(client, emp.id)
    client.post(f"/api/employees/{emp.id}/portal-token")  # rotated
    same_as_the_page(browser)

    failures = (
        db_session.query(PortalAccess)
        .filter(PortalAccess.path == url, PortalAccess.success.is_(False))
        .count()
    )
    assert failures == 4


def test_a_portal_session_gets_nothing_from_the_payroll_office_route(
    client, payroll, fake_render
):
    """The payroll office's route keeps its own rules: a portal session is
    not a SlowBooks Pro sign-in."""
    office = f"/api/payroll/{payroll['paid']['id']}/paystub/{payroll['own']}"
    browser = _portal(client, payroll["pat"]["id"])
    r = browser.get(office)
    assert r.status_code == 401
    assert r.json() == TestClient(app).get(office).json()
    # and a person signed in to SlowBooks Pro still gets any stub there
    for stub_id in (payroll["own"], payroll["other"]):
        r = client.get(f"/api/payroll/{payroll['paid']['id']}/paystub/{stub_id}")
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"


def test_the_download_is_rate_limited_like_the_portals_pages():
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[1] / "app" / "routes" / "portal.py"
    ).read_text(encoding="utf-8")
    head = source[: source.index("def portal_paystub_pdf(")]
    assert head.rstrip().endswith(
        '@router.get("/portal/paystubs/{stub_id}/pdf")\n@limiter.limit("30/minute")'
    )
    # registered before the /portal/{token}/... claim links
    assert source.index("def portal_paystub_pdf(") < source.index(
        '@router.get("/portal/{token}")'
    )
