# ============================================================================
# What an import says before it writes and after (#1707).
#
# A dry run and the import it precedes find the same things, so their notes
# are built once; but "it will be created" is right only before, and "it was
# created" only after. A TwoTense is a plain string that carries both
# sentences: the dry run's answer passes its notes through as_planned(), the
# import's through as_done(), and a note that reads the same at both stages
# stays an ordinary string.
# ============================================================================


class TwoTense(str):
    """A note that reads ``planned`` before the import and ``done`` after.
    As a string it is the planned sentence unless ``value`` says otherwise."""

    planned: str
    done: str

    def __new__(cls, planned: str, done: str, value: str | None = None):
        note = super().__new__(cls, planned if value is None else value)
        note.planned = str(planned)
        note.done = str(done)
        return note


def as_planned(notes) -> list[str]:
    """The notes as they read before anything is written."""
    return [
        TwoTense(n.planned, n.done, n.planned) if isinstance(n, TwoTense) else n
        for n in notes
    ]


def as_done(notes) -> list[str]:
    """The notes as they read once the import has written."""
    return [
        TwoTense(n.planned, n.done, n.done) if isinstance(n, TwoTense) else n
        for n in notes
    ]
