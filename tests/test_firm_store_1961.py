"""The firm directory (#1961, stage 1): an install's firm profile and staff.

One JSON file in the data folder, outside every company file: the firm's
name and each person's username, display name, role, active flag, password
hash and failed sign-in count. These tests cover the store alone: reading
and writing it, its permissions, the sign-in check with its lockout, the
firm's own log and the copy put beside the backups. The passwords are made
up each run (tests/made_up.py); nothing here sleeps: the lockout reads an
injected clock.
"""

import json
import os
import stat
from pathlib import Path

import pytest

from app.services import firm_store
from tests import made_up


@pytest.fixture
def firm_dir(tmp_path, monkeypatch):
    """A data folder of its own, on an install that can hold a firm profile."""
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        firm_store,
        "DATABASE_URL",
        "sqlite:///" + (tmp_path / "companies" / "alpha.db").as_posix(),
    )
    firm_store.forget_cache()
    yield tmp_path
    firm_store.forget_cache()


class Clock:
    def __init__(self, at=1_800_000_000.0):
        self.at = at

    def __call__(self):
        return self.at


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(firm_store, "clock", c)
    return c


def _firm(password=None):
    password = password or made_up.password()
    firm_store.create("Lantern Hill Bookkeeping", "Morgan", "Morgan Reyes", password)
    return password


def test_no_file_is_no_firm_profile(firm_dir):
    assert firm_store.exists() is False
    assert firm_store.load() is None
    assert firm_store.people() == []
    assert firm_store.person("morgan") is None
    assert firm_store.check_sign_in("morgan", made_up.password()) is None


def test_a_postgresql_server_never_has_one(firm_dir, monkeypatch):
    _firm()
    assert firm_store.exists() is True
    monkeypatch.setattr(firm_store, "DATABASE_URL", "postgresql://db/books")
    firm_store.forget_cache()
    assert firm_store.supported() is False
    assert firm_store.exists() is False
    assert firm_store.load() is None
    with pytest.raises(firm_store.FirmError):
        firm_store.create("Another", "pat", "Pat", made_up.password())


def test_the_in_memory_database_never_has_one(firm_dir, monkeypatch):
    monkeypatch.setattr(firm_store, "DATABASE_URL", "sqlite:///:memory:")
    assert firm_store.supported() is False


def test_creating_the_firm_makes_its_first_administrator(firm_dir):
    password = _firm()
    data = json.loads((firm_dir / "firm.json").read_text(encoding="utf-8"))
    assert data["name"] == "Lantern Hill Bookkeeping"
    assert len(data["firm_id"]) == 32
    person = data["people"]["morgan"]  # stored lowercase
    assert person["role"] == "admin"
    assert person["is_active"] is True
    assert person["display_name"] == "Morgan Reyes"
    assert "sign_in_tries" not in person
    assert person["must_change_password"] is False
    # an argon2 hash, never the password
    assert person["password_hash"].startswith("$argon2")
    assert password not in (firm_dir / "firm.json").read_text(encoding="utf-8")
    assert firm_store.is_admin("MORGAN") is True
    assert firm_store.firm_name() == "Lantern Hill Bookkeeping"


def test_a_second_firm_profile_is_refused(firm_dir):
    _firm()
    before = (firm_dir / "firm.json").read_text(encoding="utf-8")
    with pytest.raises(firm_store.FirmExists):
        firm_store.create("Another Firm", "pat", "Pat", made_up.password())
    assert (firm_dir / "firm.json").read_text(encoding="utf-8") == before


@pytest.mark.parametrize(
    "name, username, short",
    [
        ("", "morgan", False),
        ("Firm", "mo", False),
        ("Firm", "has space", False),
        ("Firm", "operator", False),
        ("Firm", "system", False),
        ("Firm", "morgan", True),
    ],
)
def test_what_creating_refuses(firm_dir, name, username, short):
    password = made_up.password()[:4] if short else made_up.password()
    with pytest.raises(firm_store.FirmError):
        firm_store.create(name, username, "", password)
    assert not (firm_dir / "firm.json").exists()
    assert firm_store.exists() is False


def _owner_only(path):
    """The file is there, and off Windows its mode is the owner's alone.
    Windows keeps access in the folder's list (the Server Edition install
    script sets it on the data folder), so there the file being written
    where it belongs is what this can say."""
    assert path.is_file() and not path.is_symlink(), path
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, path


def test_the_file_is_readable_by_its_owner_only(firm_dir):
    _firm()
    target = firm_dir / "firm.json"
    _owner_only(target)
    # and stays so through a change, which writes a new file over it
    firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    _owner_only(target)
    _owner_only(firm_dir / "firm.json.bak")
    _owner_only(firm_dir / "firm-audit.log")


def test_the_file_is_private_whatever_the_umask(firm_dir):
    old = os.umask(0)
    try:
        _firm()
        firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    finally:
        os.umask(old)
    for name in ("firm.json", "firm.json.bak", "firm-audit.log"):
        _owner_only(firm_dir / name)


def test_a_write_leaves_no_temporary_file_and_is_whole(firm_dir):
    _firm()
    for n in range(3):
        firm_store.add_person("morgan", f"staff{n}", "", "bookkeeper")
    assert sorted(p.name for p in firm_dir.iterdir()) == [
        ".firm.lock",  # empty: what one change at a time is held on
        "firm-audit.log",
        "firm.json",
        "firm.json.bak",
    ]
    assert (firm_dir / ".firm.lock").read_bytes() == b""
    assert len(json.loads((firm_dir / "firm.json").read_text("utf-8"))["people"]) == 4


def test_a_failed_write_keeps_the_old_file(firm_dir, monkeypatch):
    _firm()
    before = (firm_dir / "firm.json").read_text(encoding="utf-8")

    def broken(*_args, **_kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as patched:
        patched.setattr(firm_store.os, "replace", broken)
        with pytest.raises(OSError):
            firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    firm_store.forget_cache()
    assert (firm_dir / "firm.json").read_text(encoding="utf-8") == before
    assert [p.name for p in firm_dir.iterdir() if p.name.endswith(".tmp")] == []


def test_a_damaged_file_is_still_a_firm_install(firm_dir):
    """A directory that cannot be read must not turn the install back into
    one whose sign-in screen names every company."""
    _firm()
    (firm_dir / "firm.json").write_text("{not json", encoding="utf-8")
    firm_store.forget_cache()
    assert firm_store.exists() is True
    with pytest.raises(firm_store.FirmError):
        firm_store.load()
    assert firm_store.check_sign_in("morgan", made_up.password()) is None
    assert firm_store.session_current("morgan", 0) is False


def test_an_empty_file_is_no_firm_profile_and_can_be_claimed(firm_dir):
    """What is left when the app stops between claiming the file and
    filling it: nothing was made, so nothing is there."""
    (firm_dir / "firm.json").write_bytes(b"")
    firm_store.forget_cache()
    assert firm_store.exists() is False
    assert firm_store.load() is None
    assert firm_store.people() == []
    assert firm_store.check_sign_in("morgan", made_up.password()) is None
    with pytest.raises(firm_store.FirmError, match="no firm profile"):
        firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    password = _firm()
    assert firm_store.exists() is True
    assert firm_store.check_sign_in("morgan", password) is not None
    # one that is there is still not made twice
    with pytest.raises(firm_store.FirmExists):
        _firm()


def test_a_file_with_anything_in_it_is_never_claimed_over(firm_dir):
    (firm_dir / "firm.json").write_text("\n", encoding="utf-8")
    firm_store.forget_cache()
    assert firm_store.exists() is True
    with pytest.raises(firm_store.FirmExists):
        _firm()
    assert (firm_dir / "firm.json").read_text(encoding="utf-8") == "\n"


def test_the_right_password_signs_in_and_a_wrong_one_does_not(firm_dir, clock):
    password = _firm()
    assert firm_store.check_sign_in("morgan", made_up.password()) is None
    found = firm_store.check_sign_in("Morgan ", password)
    assert found is not None
    username, record = found
    assert username == "morgan"
    assert record["role"] == "admin"
    # a sign-in clears the count
    assert not firm_store.person("morgan").get("sign_in_tries")
    assert firm_store.person("morgan")["last_login_at"]


def test_unknown_inactive_and_wrong_all_make_one_check(firm_dir, clock, monkeypatch):
    """The same one argon2 check whoever is asked for, so the time taken
    does not say which usernames exist."""
    password = _firm()
    firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    firm_store.update_person("morgan", "lee", is_active=False)
    from app.services import auth as auth_service

    calls = []
    real = auth_service.verify_password

    def counting(plain, hashed):
        calls.append(hashed)
        return real(plain, hashed)

    monkeypatch.setattr(auth_service, "verify_password", counting)
    writes = []
    real_save = firm_store._save
    monkeypatch.setattr(
        firm_store, "_save", lambda d, k: (writes.append(1), real_save(d, k))[1]
    )
    wrong = made_up.password()
    for username, given in [
        ("nobody", wrong),
        ("lee", wrong),
        ("morgan", wrong),
        ("morgan", password),
    ]:
        calls.clear()
        writes.clear()
        firm_store.check_sign_in(username, given)
        assert len(calls) == 1, username
        assert calls[0].startswith("$argon2"), username
        assert len(writes) == 1, username


def test_a_count_that_cannot_be_written_does_not_refuse_the_right_password(
    firm_dir, clock, monkeypatch, caplog
):
    """Another process has the file open (Windows refuses the move): the
    sign-in is answered as ever, never with an error."""
    password = _firm()
    from app.services import auth as auth_service

    checks = []
    real = auth_service.verify_password

    def counting(plain, hashed):
        checks.append(1)
        return real(plain, hashed)

    monkeypatch.setattr(auth_service, "verify_password", counting)

    def refuse(target, text):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(firm_store, "_write_private", refuse)
    with caplog.at_level("WARNING", logger=firm_store.logger.name):
        found = firm_store.check_sign_in("morgan", password)
    assert found is not None and found[0] == "morgan"
    assert "could not be written" in caplog.text
    assert firm_store.check_sign_in("morgan", made_up.password()) is None
    assert firm_store.check_sign_in("nobody", made_up.password()) is None
    assert len(checks) == 3  # one check each, as ever


def test_a_profile_that_cannot_be_opened_at_sign_in_is_the_ordinary_refusal(
    firm_dir, clock, monkeypatch
):
    password = _firm()

    def refuse():
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(firm_store, "_read_file", refuse)
    assert firm_store.check_sign_in("morgan", password) is None


def test_the_move_into_place_is_tried_again_where_windows_refuses_it(
    firm_dir, monkeypatch
):
    _firm()
    # only Windows refuses the move while another process has the file open
    expected = firm_store.WINDOWS_REPLACE_PAUSES if os.name == "nt" else ()
    assert firm_store._REPLACE_PAUSES == expected
    assert sum(firm_store.WINDOWS_REPLACE_PAUSES) == pytest.approx(1.0)
    real = os.replace
    refusals = []

    def busy(src, dst):
        if len(refusals) < 3:
            refusals.append(1)
            raise PermissionError(13, "Access is denied")
        return real(src, dst)

    pauses = []
    monkeypatch.setattr(firm_store.os, "replace", busy)
    monkeypatch.setattr(firm_store, "_pause", pauses.append)
    # as on Windows, whatever this test runs on
    monkeypatch.setattr(firm_store, "_REPLACE_PAUSES", (0.05, 0.1, 0.15, 0.2))
    firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    assert firm_store.person("lee") is not None
    assert pauses == [0.05, 0.1, 0.15]
    # it gives up after about a second, with the refusal it was given

    def busy_always(src, dst):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(firm_store.os, "replace", busy_always)
    with pytest.raises(PermissionError):
        firm_store.add_person("morgan", "kim", "Kim", "bookkeeper")
    assert not list(firm_dir.glob(".firm.json.*.tmp"))


def test_the_tenth_failure_locks_for_fifteen_minutes(firm_dir, clock):
    password = _firm()
    wrong = made_up.password()
    for _ in range(9):
        assert firm_store.check_sign_in("morgan", wrong) is None
    # nine failures: not locked, the right password still signs in
    assert firm_store.locked(firm_store.person("morgan")) is False
    assert firm_store.person("morgan")["sign_in_tries"][""]["failed"] == 9
    assert firm_store.check_sign_in("morgan", password) is not None

    for _ in range(9):
        firm_store.check_sign_in("morgan", wrong)
    assert firm_store.locked(firm_store.person("morgan")) is False
    firm_store.check_sign_in("morgan", wrong)  # the tenth
    assert firm_store.locked(firm_store.person("morgan")) is True
    assert firm_store.people()[0]["locked"] is True
    # locked: the right password is refused too
    assert firm_store.check_sign_in("morgan", password) is None

    clock.at += 15 * 60 - 1
    assert firm_store.check_sign_in("morgan", password) is None
    clock.at += 1
    assert firm_store.locked(firm_store.person("morgan")) is False
    assert firm_store.check_sign_in("morgan", password) is not None
    assert not firm_store.person("morgan").get("sign_in_tries")


def test_attempts_while_locked_do_not_lengthen_the_lock(firm_dir, clock):
    password = _firm()
    wrong = made_up.password()
    for _ in range(10):
        firm_store.check_sign_in("morgan", wrong)
    until = firm_store.person("morgan")["sign_in_tries"][""]["locked_until"]
    clock.at += 60
    for _ in range(3):
        firm_store.check_sign_in("morgan", wrong)
    assert firm_store.person("morgan")["sign_in_tries"][""] == {
        "failed": 0,
        "locked_until": until,
        "at": until - firm_store.LOCKOUT_SECONDS,
    }
    clock.at = until
    assert firm_store.check_sign_in("morgan", password) is not None


def test_the_lock_is_for_one_username_from_one_address(firm_dir, clock):
    password = _firm()
    wrong = made_up.password()
    here, there = "192.0.2.10", "192.0.2.20"
    for _ in range(10):
        assert firm_store.check_sign_in("morgan", wrong, address=here) is None
    # from the address the wrong passwords came from, the right one is refused
    assert firm_store.check_sign_in("morgan", password, address=here) is None
    assert firm_store.locked_at(firm_store.person("morgan"), here) is True
    assert firm_store.locked_at(firm_store.person("morgan"), there) is False
    # the person at another computer signs in
    assert firm_store.check_sign_in("morgan", password, address=there) is not None
    # which does not lift the lock where the wrong passwords came from
    assert firm_store.check_sign_in("morgan", password, address=here) is None
    # Firm Staff still says a sign-in of theirs is locked, and until when
    shown = firm_store.people()[0]
    assert shown["locked"] is True and shown["locked_until"]
    clock.at += firm_store.LOCKOUT_SECONDS
    assert firm_store.check_sign_in("morgan", password, address=here) is not None
    assert firm_store.people()[0]["locked"] is False


def test_a_sign_in_clears_the_count_of_its_own_address_only(firm_dir, clock):
    password = _firm()
    wrong = made_up.password()
    here, there = "192.0.2.10", "192.0.2.20"
    for _ in range(9):
        firm_store.check_sign_in("morgan", wrong, address=here)
    assert firm_store.check_sign_in("morgan", password, address=there) is not None
    firm_store.check_sign_in("morgan", wrong, address=here)  # its tenth
    assert firm_store.locked_at(firm_store.person("morgan"), here) is True


def test_the_addresses_remembered_for_a_person_are_capped(firm_dir, clock):
    password = _firm()
    wrong = made_up.password()
    extra = 5
    for n in range(firm_store.TRIES_ADDRESSES_KEPT + extra):
        clock.at += 1
        firm_store.check_sign_in("morgan", wrong, address=f"198.51.100.{n}")
    kept = firm_store.person("morgan")["sign_in_tries"]
    assert len(kept) == firm_store.TRIES_ADDRESSES_KEPT
    # the oldest went first
    assert "198.51.100.0" not in kept and f"198.51.100.{extra}" in kept
    # an address with nothing against it for fifteen minutes is forgotten
    clock.at += firm_store.LOCKOUT_SECONDS
    assert firm_store.check_sign_in("morgan", password, address="192.0.2.1")
    assert not firm_store.person("morgan").get("sign_in_tries")


def test_an_address_is_kept_short(firm_dir, clock):
    _firm()
    firm_store.check_sign_in("morgan", made_up.password(), address="a" * 300)
    (key,) = firm_store.person("morgan")["sign_in_tries"]
    assert len(key) <= 64


def test_the_lock_is_one_persons(firm_dir, clock):
    _firm()
    added = firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    wrong = made_up.password()
    for _ in range(10):
        firm_store.check_sign_in("morgan", wrong)
    assert firm_store.check_sign_in("lee", added["password"]) is not None


def test_adding_a_person_gives_a_one_time_password(firm_dir):
    _firm()
    added = firm_store.add_person("morgan", "Lee", "", "bookkeeper")
    assert added["username"] == "lee"
    assert added["display_name"] == "Lee"
    assert added["must_change_password"] is True
    assert len(added["password"]) == 16
    assert added["password"] not in (firm_dir / "firm.json").read_text("utf-8")
    assert "password_hash" not in added
    with pytest.raises(firm_store.FirmError):
        firm_store.add_person("morgan", "lee", "", "bookkeeper")
    with pytest.raises(firm_store.FirmError):
        firm_store.add_person("morgan", "kim", "", "owner")


def test_turning_a_sign_in_off_ends_sessions_and_refuses_the_password(firm_dir):
    _firm()
    added = firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    version = firm_store.person("lee")["session_version"]
    assert firm_store.session_current("lee", version) is True
    firm_store.update_person("morgan", "lee", is_active=False)
    assert firm_store.session_current("lee", version) is False
    assert firm_store.check_sign_in("lee", added["password"]) is None
    # back on: a new session version, so the old session stays ended
    firm_store.update_person("morgan", "lee", is_active=True)
    assert firm_store.session_current("lee", version) is False
    assert firm_store.check_sign_in("lee", added["password"]) is not None


def test_a_role_change_ends_sessions_and_a_rename_does_not(firm_dir):
    _firm()
    firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    version = firm_store.person("lee")["session_version"]
    firm_store.update_person("morgan", "lee", display_name="Lee Okafor")
    assert firm_store.session_current("lee", version) is True
    firm_store.update_person("morgan", "lee", role="bookkeeper")  # the same role
    assert firm_store.session_current("lee", version) is True
    firm_store.update_person("morgan", "lee", role="readonly")
    assert firm_store.session_current("lee", version) is False


def test_the_last_administrator_stays(firm_dir):
    _firm()
    firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    with pytest.raises(firm_store.FirmError) as refused:
        firm_store.update_person("morgan", "morgan", is_active=False)
    assert str(refused.value) == firm_store.LAST_ADMIN_MESSAGE
    with pytest.raises(firm_store.FirmError):
        firm_store.update_person("morgan", "morgan", role="bookkeeper")
    firm_store.update_person("morgan", "lee", role="admin")
    firm_store.update_person("lee", "morgan", role="bookkeeper")
    assert firm_store.is_admin("morgan") is False


def test_a_reset_gives_a_one_time_password_and_lifts_a_lock(firm_dir, clock):
    password = _firm()
    firm_store.add_person("morgan", "lee", "Lee", "admin")
    wrong = made_up.password()
    for _ in range(10):
        firm_store.check_sign_in("morgan", wrong)
    version = firm_store.person("morgan")["session_version"]
    out = firm_store.reset_password("lee", "morgan")
    assert firm_store.session_current("morgan", version) is False
    assert firm_store.check_sign_in("morgan", password) is None
    found = firm_store.check_sign_in("morgan", out["password"])
    assert found is not None and found[1]["must_change_password"] is True


def test_setting_ones_own_password(firm_dir):
    password = _firm()
    new = made_up.password()
    with pytest.raises(firm_store.FirmError):
        firm_store.set_own_password("morgan", new[:5])
    version = firm_store.set_own_password("morgan", new)
    assert firm_store.session_current("morgan", version) is True
    assert firm_store.session_current("morgan", version - 1) is False
    assert firm_store.check_sign_in("morgan", password) is None
    assert firm_store.check_sign_in("morgan", new) is not None


def test_direct_sign_in_codes(firm_dir):
    _firm()
    assert firm_store.link_for("alpha.db") is None
    code = firm_store.make_link("morgan", "alpha.db")
    assert firm_store.company_for_link(code) == "alpha.db"
    assert firm_store.link_for("alpha.db") == code
    assert firm_store.company_for_link(code[:-1] + "x") is None
    assert firm_store.company_for_link("alpha.db") is None
    assert firm_store.company_for_link(None) is None
    # a new code replaces the old one
    second = firm_store.make_link("morgan", "alpha.db")
    assert firm_store.company_for_link(code) is None
    assert firm_store.company_for_link(second) == "alpha.db"
    assert firm_store.remove_link("morgan", "alpha.db") is True
    assert firm_store.company_for_link(second) is None
    assert firm_store.remove_link("morgan", "alpha.db") is False


def test_every_change_is_in_the_firms_own_log(firm_dir, clock):
    password = _firm()
    added = firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    firm_store.update_person("morgan", "lee", role="readonly")
    firm_store.update_person("morgan", "lee", is_active=False)
    firm_store.reset_password("morgan", "lee")
    firm_store.set_own_password("morgan", made_up.password())
    firm_store.make_link("morgan", "alpha.db")
    firm_store.remove_link("morgan", "alpha.db")
    lines = firm_store.audit_lines()
    assert [(e["action"], e["actor"], e["subject"]) for e in reversed(lines)] == [
        ("firm created", "morgan", "morgan"),
        ("person added", "morgan", "lee"),
        ("person changed", "morgan", "lee"),
        ("person changed", "morgan", "lee"),
        ("password reset", "morgan", "lee"),
        ("password changed", "morgan", "morgan"),
        ("direct sign-in link made", "morgan", "alpha.db"),
        ("direct sign-in link removed", "morgan", "alpha.db"),
    ]
    assert lines[-3]["details"] == {"role": "readonly"}
    assert lines[-4]["details"] == {"is_active": False}
    # never a password or a hash
    text = (firm_dir / "firm-audit.log").read_text(encoding="utf-8")
    assert password not in text
    assert added["password"] not in text
    assert "argon2" not in text


def test_a_lock_is_logged(firm_dir, clock):
    _firm()
    wrong = made_up.password()
    for _ in range(10):
        firm_store.check_sign_in("morgan", wrong)
    newest = firm_store.audit_lines()[0]
    assert (newest["action"], newest["subject"]) == ("sign-in locked", "morgan")


def test_a_change_with_nothing_changed_writes_no_line(firm_dir):
    _firm()
    before = len(firm_store.audit_lines())
    firm_store.update_person("morgan", "morgan", role="admin", is_active=True)
    assert len(firm_store.audit_lines()) == before


def test_the_log_never_takes_a_credential(firm_dir):
    _firm()
    secret = made_up.password()
    firm_store.audit("morgan", "test", "x", {"password": secret, "role": "admin"})
    assert firm_store.audit_lines()[0]["details"] == {"role": "admin"}
    assert secret not in (firm_dir / "firm-audit.log").read_text(encoding="utf-8")


def test_a_copy_goes_beside_the_backups(firm_dir):
    _firm()
    backups = firm_dir / "backups"
    made = firm_store.copy_to_backups(backups)
    assert made is not None and made.parent == backups
    assert made.read_text("utf-8") == (firm_dir / "firm.json").read_text("utf-8")
    if os.name != "nt":
        assert stat.S_IMODE(made.stat().st_mode) == 0o600
    # unchanged since: no second copy
    assert firm_store.copy_to_backups(backups) is None
    firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    assert firm_store.copy_to_backups(backups) is not None
    assert len(list(backups.glob("firm-directory-*.json"))) == 2


def test_only_the_newest_copies_are_kept(firm_dir):
    _firm()
    backups = firm_dir / "backups"
    for n in range(firm_store.BACKUP_KEEP + 3):
        firm_store.update_person("morgan", "morgan", display_name=f"Morgan {n}")
        firm_store.copy_to_backups(backups)
    copies = sorted(backups.glob("firm-directory-*.json"))
    assert len(copies) == firm_store.BACKUP_KEEP
    assert copies[-1].read_text("utf-8") == (firm_dir / "firm.json").read_text("utf-8")


def test_no_firm_profile_copies_nothing(firm_dir):
    assert firm_store.copy_to_backups(firm_dir / "backups") is None
    assert not (firm_dir / "backups").exists()


def test_two_processes_changing_the_directory_lose_nothing(firm_dir):
    """The desktop app runs a server per open company, each with the same
    directory: a wrong password counted by one and a person added by
    another both land."""
    import subprocess
    import sys
    import textwrap

    firm_store.create(
        "Lantern Hill Bookkeeping", "morgan", "Morgan", made_up.password()
    )
    script = textwrap.dedent("""
        import sys
        from app.services import firm_store
        firm_store.DATABASE_URL = sys.argv[1]
        for i in range(15):
            firm_store.add_person("morgan", f"p{sys.argv[2]}x{i}", "", "readonly")
        """)
    env = dict(os.environ, SLOWBOOKS_DATA_DIR=str(firm_dir))
    root = Path(__file__).resolve().parents[1]
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", script, firm_store.DATABASE_URL, str(n)],
            cwd=root,
            env=env,
        )
        for n in range(3)
    ]
    assert [p.wait(timeout=120) for p in procs] == [0, 0, 0]
    firm_store.forget_cache()
    assert len(firm_store.people()) == 1 + 45
    lines = firm_store.audit_lines(0)
    assert sum(1 for line in lines if line["action"] == "person added") == 45
