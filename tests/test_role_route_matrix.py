"""Every operation the app serves, against every role (#1935).

`tests/role_route_matrix.txt` is the table: one line per operation (method
and path, from the app's own route table), with a mark for each role whose
sign-in the request gate lets through to it, and one for a Bookkeeper whose
sign-in has Can run payroll (#2010). This test builds the table
again and compares. A new or renamed operation, or a change to the gate's
rules, fails it until the table is made again and the changed lines are read
in the diff:

    UPDATE_ROLE_MATRIX=1 python3 -m pytest tests/test_role_route_matrix.py -q

How the table is built. Nothing here knows a rule. Each operation is put to
the real gate, `app.main._require_session`, as a request with a signed-in
session of each role, and once with no sign-in at all. The gate either hands
the request on (allowed) or answers it itself (refused). No handler runs and
no HTTP request is made, so 1,200-odd operations take about a second. Two
lookups of the books are stood in for, neither a rule: the session's user
row, answered as the real lookup answers for a row with the role and the
Can run payroll box the session carries, and whether the books are an
accountant's copy (they are not). `test_the_table_agrees_with_real_requests` then
sends a dozen operations, spread across kinds, through the whole app as
real requests from real user rows and checks each against its line.

What the table does not say. It pins the gate: a person's sign-in, by role.
It does not pin:

  * what a handler decides after the gate lets a request in. Where the
    handler, or a function of its own module that it calls, looks at the
    role, the line ends "[handler: ...]" with the helpers it reaches. That is
    read from the source, one module deep: a role check made in another
    module on the handler's behalf is not seen, and the note says a check
    exists, not what it decides.
  * what an answer leaves out for a role (an employee's pay fields, an
    estimate's cost side, a pay link, donor names): the operation is allowed
    and the answer is narrower.
  * API tokens: what is refused to every token (users, tokens, the AI
    assistant connection, bank documents, combined reports, restore), a
    token's permissions and API packs.
  * state that is not a role: an accountant's copy, a one-time password not
    yet replaced, hidden donor identity, the idle timeout.
"""

import ast
import asyncio
import inspect
import os
import re
import secrets
import sys
from pathlib import Path

import pytest
from starlette.requests import Request
from starlette.responses import Response

import app.main as main_module
from app.main import _role_refusal, app
from app.models.users import VALID_ROLES, User
from app.routes import _roles
from app.services import auth as auth_service
from app.services.auth import SESSION_PAYROLL_KEY
from tests import made_up
from tests.test_sensitive_route_auth_contract import _fill_params, _iter_app_routes

TABLE = Path(__file__).with_name("role_route_matrix.txt")
UPDATE = "UPDATE_ROLE_MATRIX"
COMMAND = f"{UPDATE}=1 python3 -m pytest tests/test_role_route_matrix.py -q"

# The table's columns, in order: the mark, the role, and whether the
# sign-in has Can run payroll (#2010; a Bookkeeper's only).
COLUMNS = (
    ("A", "admin", False),
    ("B", "bookkeeper", False),
    ("P", "bookkeeper", True),
    ("C", "accountant", False),
    ("R", "readonly", False),
)
assert {role for _mark, role, _box in COLUMNS} == set(VALID_ROLES)
REFUSED = "-"
# answered with no sign-in: the gate asks nobody, so no role is marked
OPEN = "open"

HEADER = f"""\
# Every operation SlowBooks Pro serves, and the roles whose sign-in the
# request gate (app.main._require_session) lets through to it.
#
# Made by tests/test_role_route_matrix.py, which asks the gate itself. After
# adding or renaming an operation, or changing a role's access, make it again
# and read the changed lines:
#
#     {COMMAND}
#
# A administrator   B bookkeeper   P bookkeeper who can run payroll
# C accountant      R read-only    - refused
# open             answered with no sign-in (the gate asks nobody)
# [handler: ...]   the handler also looks at the role, through these helpers;
#                  what it then decides is not in this table
#
# The gate's answer only: see the test's own notes for what that leaves out.
"""


# ---- the operations --------------------------------------------------------


def _operations():
    """(method, path, endpoint, dependency callables) for every operation in
    the route table, HEAD and OPTIONS left out as the auth contract does."""
    seen = {}
    for route in _iter_app_routes(app.routes):
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None) or ()
        endpoint = getattr(route, "endpoint", None)
        for method in methods:
            if method in ("HEAD", "OPTIONS"):
                continue
            # the first route registered for a method and path is the one
            # that answers
            seen.setdefault((path, method), (endpoint, _dependency_calls(route)))
    return [
        (method, path, endpoint, calls)
        for (path, method), (endpoint, calls) in sorted(seen.items())
    ]


def _dependency_calls(route):
    found, stack = [], list(
        getattr(getattr(route, "dependant", None), "dependencies", [])
    )
    while stack:
        dep = stack.pop()
        if dep.call is not None:
            found.append(dep.call)
        stack.extend(dep.dependencies)
    return found


# ---- asking the gate -------------------------------------------------------

_PASSED = Response(status_code=204)


async def _handed_on(_request):
    return _PASSED


async def _gate_lets_through(method: str, path: str, session: dict) -> bool:
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [],
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
        "app": app,
        "session": dict(session),
        "state": {},
    }
    answer = await main_module._require_session(Request(scope), _handed_on)
    return answer is _PASSED


def _ask_the_gate(operations, monkeypatch):
    """{(method, path): "ABCR" marks or OPEN}, from the gate's own answers."""
    # The lookup of the session's user row, answered without the database
    # (which is what makes seven thousand questions take a second): the row
    # is good, its role is the one the session carries, and the real lookup
    # has left the row's Can run payroll box in the session, as the session
    # asked about already has it.
    monkeypatch.setattr(
        main_module,
        "_check_session_user",
        lambda session: ("ok", session.get("role"), 0),
    )
    # ... and these books are not an accountant's copy, whatever a test
    # before this one left in that answer's few seconds of memory
    from app.services import accountants_copy

    monkeypatch.setattr(accountants_copy, "mode", lambda: None)
    # the gate tells the scheduler of each sign-in it lets through
    from app.services import scheduler

    monkeypatch.setattr(scheduler, "note_sign_in", lambda *_a, **_k: None)

    async def ask_all():
        out = {}
        for method, path, _endpoint, _calls in operations:
            filled = _fill_params(path)
            if await _gate_lets_through(method, filled, {}):
                out[(method, path)] = OPEN
                continue
            marks = ""
            for mark, role, box in COLUMNS:
                session = {
                    "authenticated": True,
                    "role": role,
                    "username": role,
                    SESSION_PAYROLL_KEY: box,
                }
                allowed = await _gate_lets_through(method, filled, session)
                marks += mark if allowed else REFUSED
            out[(method, path)] = marks
        return out

    return asyncio.run(ask_all())


# ---- what a handler looks at itself ----------------------------------------

# every function app.routes._roles defines: the ways a route asks the role
_ROLE_HELPERS = frozenset(
    name
    for name, value in vars(_roles).items()
    if inspect.isfunction(value)
    and value.__module__ == _roles.__name__
    and not name.startswith("_")
)
# ... and the session's own copy, read directly
_SESSION_ROLE_RE = re.compile(r"""session(?:\.get\(|\[)\s*["']role["']""")
SESSION_ROLE = "session role"
_module_cache: dict = {}


def _module_functions(module_name: str) -> dict:
    """{function name: (names it mentions, reads the session's role)} for
    the module's top-level functions."""
    if module_name not in _module_cache:
        found = {}
        module = sys.modules.get(module_name)
        try:
            source = inspect.getsource(module)
        except (OSError, TypeError):
            source = ""
        # a module that names no helper and never reads the session's role
        # has nothing to find: not parsed
        if not _SESSION_ROLE_RE.search(source) and not any(
            helper in source for helper in _ROLE_HELPERS
        ):
            source = ""
        tree = ast.parse(source) if source else ast.Module(body=[], type_ignores=[])
        lines = source.splitlines()
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = set()
            for inner in ast.walk(node):
                if isinstance(inner, ast.Name):
                    names.add(inner.id)
                elif isinstance(inner, ast.Attribute):
                    names.add(inner.attr)
                elif isinstance(inner, ast.ImportFrom):
                    names.update(alias.name for alias in inner.names)
            text = "\n".join(lines[node.lineno - 1 : node.end_lineno])
            found[node.name] = (names, bool(_SESSION_ROLE_RE.search(text)))
        _module_cache[module_name] = found
    return _module_cache[module_name]


def _role_checks_of(func) -> set:
    """The role helpers `func` reaches, itself or through functions of its
    own module."""
    module_name = getattr(func, "__module__", None)
    name = getattr(func, "__name__", None)
    if not module_name or not name:
        return set()
    if module_name == _roles.__name__:
        return {name} if name in _ROLE_HELPERS else set()
    functions = _module_functions(module_name)
    reached, todo, seen = set(), [name], set()
    while todo:
        current = todo.pop()
        if current in seen or current not in functions:
            continue
        seen.add(current)
        names, reads_session = functions[current]
        reached |= names & _ROLE_HELPERS
        if reads_session:
            reached.add(SESSION_ROLE)
        todo.extend(names & functions.keys())
    return reached


def _handler_note(endpoint, calls) -> str:
    reached = set()
    for func in [endpoint, *calls]:
        reached |= _role_checks_of(func)
    return f"  [handler: {', '.join(sorted(reached))}]" if reached else ""


# ---- the table -------------------------------------------------------------


def _build_table(monkeypatch) -> str:
    operations = _operations()
    marks = _ask_the_gate(operations, monkeypatch)
    lines = [
        f"{marks[(method, path)]}  {method:<7}{path}{_handler_note(endpoint, calls)}"
        for method, path, endpoint, calls in operations
    ]
    return HEADER + "\n".join(lines) + "\n"


def _rows(text: str) -> dict:
    """{(method, path): (marks, handler note)} from a table's text."""
    out = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        marks, method, rest = line.split(None, 2)
        path, _, note = rest.partition("  [handler: ")
        out[(method, path)] = (marks, note.rstrip("]"))
    return out


def _line(key, row) -> str:
    marks, note = row
    return f"{marks}  {key[0]} {key[1]}" + (f"  [handler: {note}]" if note else "")


def test_every_operation_is_in_the_table(db_engine, monkeypatch):
    # db_engine: the gate reads which company a sign-in belongs to from the
    # books, so it is given the suite's empty ones to read
    built = _build_table(monkeypatch)
    if os.environ.get(UPDATE):
        TABLE.write_text(built, encoding="utf-8")
    assert TABLE.exists(), f"{TABLE.name} is missing. Make it: {COMMAND}"
    kept = TABLE.read_text(encoding="utf-8")
    if built == kept:
        return
    now, then = _rows(built), _rows(kept)
    problems = []
    for key in sorted(now.keys() - then.keys(), key=lambda k: (k[1], k[0])):
        problems.append(f"not in the table yet:    {_line(key, now[key])}")
    for key in sorted(then.keys() - now.keys(), key=lambda k: (k[1], k[0])):
        problems.append(f"no longer served:        {_line(key, then[key])}")
    for key in sorted(now.keys() & then.keys(), key=lambda k: (k[1], k[0])):
        if now[key] != then[key]:
            problems.append(
                f"changed:                 {_line(key, then[key])}\n"
                f"                     to: {_line(key, now[key])}"
            )
    if not problems:
        problems.append("the notes at the top, or the order of the lines")
    pytest.fail(
        f"{TABLE.name} no longer matches what the app serves and the gate "
        f"allows ({len(problems)} line(s)). If each change below is meant, "
        f"make the table again and read its diff:\n\n    {COMMAND}\n\n"
        + "\n".join(problems),
        pytrace=False,
    )


def test_the_table_is_the_whole_route_table():
    """A FastAPI upgrade that changes the route table's shape fails here,
    not by quietly emptying the table."""
    rows = _rows(TABLE.read_text(encoding="utf-8"))
    assert len(rows) > 1000
    served = {(method, path) for method, path, _e, _c in _operations()}
    assert served == set(rows)
    for marks, _note in rows.values():
        assert marks == OPEN or re.fullmatch(r"[A-][B-][P-][C-][R-]", marks), marks
        # the box only adds to a Bookkeeper's sign-in, and never reaches
        # what an administrator's does not
        assert marks == OPEN or "B" not in marks or "P" in marks, marks
        assert marks == OPEN or "P" not in marks or "A" in marks, marks


# ---- the table against real requests ---------------------------------------

# A dozen operations, spread across kinds: a read and a write of the daily
# books, the accountant's own write, the audit log, payroll, a setting, the
# employee directory and a sealed part of it, a read that is a step in
# sending, the print address every role may make, a person's own preference,
# a delete, and one that asks for no sign-in; and for a Bookkeeper who can
# run payroll, a payroll read, a payroll write and the direct deposit file,
# which stays an administrator's. What each should answer comes from its
# line in the table, not from here.
SPOT_CHECKS = (
    ("GET", "/api/invoices"),
    ("POST", "/api/invoices"),
    ("POST", "/api/journal"),
    ("GET", "/api/audit"),
    ("GET", "/api/payroll"),
    ("POST", "/api/payroll"),
    ("GET", "/api/payroll/{run_id}/nacha"),
    ("PUT", "/api/settings"),
    ("GET", "/api/employees"),
    ("GET", "/api/employees/{emp_id}/bank-accounts"),
    ("GET", "/api/payments/payment-link/{invoice_id}"),
    ("POST", "/api/print-tokens"),
    ("PUT", "/api/preferences/{key}"),
    ("DELETE", "/api/customers/{customer_id}"),
    ("GET", "/health"),
)


def _people(db_session) -> dict:
    """A user row for each column: {mark: (role, username, password)}."""
    people = {}
    for mark, role, box in COLUMNS:
        name, word = f"{role}-{secrets.token_hex(3)}", made_up.password()
        db_session.add(
            User(
                username=name,
                display_name=role.title(),
                password_hash=auth_service.hash_password(word),
                role=role,
                is_active=True,
                allow_payroll=box,
            )
        )
        people[mark] = (role, name, word)
    db_session.commit()
    return people


def test_the_table_agrees_with_real_requests(client, db_session):
    rows = _rows(TABLE.read_text(encoding="utf-8"))
    missing = [op for op in SPOT_CHECKS if op not in rows]
    assert not missing, f"choose other operations to send: {missing} are gone"
    # the choice still covers each kind of line the table has
    kinds = {rows[op][0] for op in SPOT_CHECKS}
    assert {OPEN, "ABPCR", "ABP--", "A-P--", "A----"} <= kinds, kinds
    assert len(kinds) >= 7, kinds

    def send(method, path):
        body = None if method in ("GET", "DELETE") else {}
        return client.request(method, _fill_params(path), json=body)

    for mark, (role, name, word) in _people(db_session).items():
        client.post("/api/auth/logout")
        r = client.post("/api/auth/login", json={"username": name, "password": word})
        assert r.status_code == 200, r.text
        for method, path in SPOT_CHECKS:
            marks = rows[(method, path)][0]
            answer = send(method, path)
            # the gate's refusal: a 403 carrying the gate's own sentence
            sentence = _role_refusal(role, method, _fill_params(path))
            refused = (
                answer.status_code == 403 and answer.json().get("detail") == sentence
            )
            expected = marks == OPEN or mark in marks
            assert refused is (not expected), (
                f"{method} {path} as {mark} ({role}): the table says {marks}, the app "
                f"answered {answer.status_code} {answer.text[:200]}"
            )
            assert answer.status_code != 401, (method, path, mark)

    # no sign-in: only the open line answers
    client.post("/api/auth/logout")
    for method, path in SPOT_CHECKS:
        answer = send(method, path)
        assert (answer.status_code != 401) is (rows[(method, path)][0] == OPEN), (
            method,
            path,
            answer.status_code,
        )
