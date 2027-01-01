"""Who is asking: the role behind a request, for routes that shape their
answer by it (the RBAC middleware in app.main decides allow/deny; this is
for the allowed-but-narrower case).

A session carries its role; an API token carries its own (the middleware
stamps ``request.state.token_principal``). A legacy single-user session has
no role and is the admin."""

from fastapi import HTTPException, Request

from app.models.users import (
    ROLE_ADMIN,
    ROLE_BOOKKEEPER,
    is_known_role,
)

# A sign-in whose role this version does not define (#1935): a company file
# edited by hand, or one a newer version gave a role this one has not heard
# of. Nothing opens for it but this sentence and Sign out.
UNKNOWN_ROLE_REFUSAL = (
    "This sign-in has a role this version of SlowBooks Pro does not know, "
    "so nothing opens for it. An administrator can set its role under "
    "Settings → Users."
)
# ... and an API token's, which an administrator replaces where tokens are kept.
UNKNOWN_ROLE_TOKEN_REFUSAL = (
    "This API token has a role this version of SlowBooks Pro does not know, "
    "so nothing opens for it. An administrator can revoke it and make a new "
    "one under Settings, API Tokens."
)
# On the refusal, so the page shows the sentence in place of the shell.
UNKNOWN_ROLE_HEADER = "X-SlowBooks-Role-Unknown"


def _carried_role(request: Request):
    """The role as the request carries it, known or not: the token's when
    a token is asking (even an empty one: it never borrows a session's), the
    session's otherwise. A legacy single-user session has none and is the
    administrator's."""
    tp = getattr(getattr(request, "state", None), "token_principal", None)
    if tp:
        return tp.get("role")
    try:
        return request.session.get("role") or ROLE_ADMIN
    except AssertionError:  # no SessionMiddleware (bare TestClient)
        return ROLE_ADMIN


def current_role(request: Request) -> str:
    """One of the roles this version defines. A request carrying any other
    value is refused here (#1935), so no route shapes an answer for a role it
    cannot name: every helper below, and every route that compares the role
    itself, is closed to it."""
    role = _carried_role(request)
    if not is_known_role(role):
        tp = getattr(getattr(request, "state", None), "token_principal", None)
        raise HTTPException(
            status_code=403,
            detail=UNKNOWN_ROLE_TOKEN_REFUSAL if tp else UNKNOWN_ROLE_REFUSAL,
            headers={UNKNOWN_ROLE_HEADER: "1"},
        )
    return role


def is_admin(request: Request) -> bool:
    return current_role(request) == ROLE_ADMIN


def reads_mail_server_words(request: Request) -> bool:
    """Whether this reader may be given a mail server's own reply to a
    failed send: an administrator signed in themselves. An API token is
    never one, whatever role it carries, so an assistant connected to the
    books never reads a reply (see app/services/email_errors.py)."""
    if getattr(getattr(request, "state", None), "token_principal", None):
        return False
    return is_admin(request)


def require_admin(request: Request) -> None:
    if not is_admin(request):
        raise HTTPException(status_code=403, detail="Admin role required")


def may_run_payroll(request: Request) -> bool:
    """An administrator, an API token an administrator let run payroll
    (#755), or a Bookkeeper's sign-in with the same box (#2010): it sees an
    employee's pay fields, which other roles see redacted. The gate stamps
    a sign-in's box on the request from the user's row each time
    (``request.state.session_payroll``), and honors a token's only on a
    Bookkeeper token."""
    if is_admin(request):
        return True
    state = getattr(request, "state", None)
    tp = getattr(state, "token_principal", None)
    if tp:
        return bool(tp.get("allow_payroll"))
    return getattr(state, "session_payroll", False) is True


def may_download_backups(request: Request) -> bool:
    """An administrator, or an API token an administrator let make backups
    (#434). A backup is the whole company, so no other role reads one."""
    if is_admin(request):
        return True
    tp = getattr(getattr(request, "state", None), "token_principal", None)
    return bool(tp and tp.get("allow_backups"))


def sees_estimate_cost(request: Request) -> bool:
    """An estimate's cost side is the contractor's own (#824): a bookkeeper
    and an administrator read it; a read-only or accountant sign-in or token
    reads the estimate without it. Named by who reads it, so a role added
    later does not read it until it is listed here."""
    return current_role(request) in (ROLE_ADMIN, ROLE_BOOKKEEPER)


def sends_documents(request: Request) -> bool:
    """Who may hold an address that takes a payment (#822): a bookkeeper or
    an administrator, the roles that send an invoice. Named by who may, as
    the estimate's cost side is."""
    return current_role(request) in (ROLE_ADMIN, ROLE_BOOKKEEPER)
