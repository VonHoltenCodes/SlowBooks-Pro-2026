"""Which account a name in an imported file means (#1435).

A chart often holds a top-level account and a sub-account with the same
short name: an "Insurance" expense, and an "Insurance" sub-account under a
payables account. The list imports keep each sub-account under its own short
name with its parent linked, and a transaction line names the top-level
account by that bare name. Every importer that looks an account up by name
reads it the one way this module says:

- a bare name (no ``Parent:`` path) is the top-level account of that name;
- with no top-level one, the only account of that name;
- with several sub-accounts and no top-level one, no account is picked: the
  line is refused with ``AmbiguousAccount``, which names the account and the
  paths it could be, so the person can name it by its whole path.

The choice never rests on the order the database returns rows in (it moved
with every posting on PostgreSQL), so SQLite and PostgreSQL answer alike.
"""

from app.services.safe_errors import DataProblem


def account_path(acct) -> str:
    """The account's "Parent:Child" path: the names up its parent chain."""
    parts: list[str] = []
    seen: set = set()
    node = acct
    while node is not None and node.id not in seen:
        seen.add(node.id)
        parts.append(node.name)
        node = node.parent
    return ":".join(reversed(parts))


def ambiguous_text(name: str, paths: list[str]) -> str:
    listed = ", ".join(f"'{p}'" for p in paths)
    return (
        f"Account '{name}' could be any of {listed}: more than one sub-account "
        "has that name and no top-level account does. Name the account by its "
        f"whole path in the file (for example '{paths[0]}')."
    )


class AmbiguousAccount(DataProblem):
    """A bare account name that several sub-accounts share, and no top-level
    account: refused, never guessed. ``paths`` are the candidates."""

    def __init__(self, name: str, accounts):
        self.name = name
        self.paths = [account_path(a) for a in accounts]
        super().__init__(ambiguous_text(name, self.paths))


def bare_name_account(name: str, matches):
    """The account a bare ``name`` means, of ``matches`` (the accounts with
    that name, in any case): None when there are none; AmbiguousAccount
    when several sub-accounts share it and no top-level account does.

    Within each rule an account whose name is spelled exactly as the file
    spells it comes first, then the lowest id, so the answer is the same
    whatever order the rows came back in."""
    if not matches:
        return None
    ordered = sorted(matches, key=lambda a: (a.name != name, a.id))
    top_level = [a for a in ordered if a.parent_id is None]
    if top_level:
        return top_level[0]
    if len(ordered) == 1:
        return ordered[0]
    exact = [a for a in ordered if a.name == name]
    if len(exact) == 1:
        return exact[0]
    raise AmbiguousAccount(name, sorted(matches, key=lambda a: a.id))
