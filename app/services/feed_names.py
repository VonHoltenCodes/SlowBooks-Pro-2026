"""A bank feed account's name, as it is kept and shown."""

import re

# seven digits or more in one run, or three or more groups of four
_LONG_NUMBER = re.compile(r"\d{7,}|\d{4}(?:[ \-]\d{4}){2,}")
_YEAR = re.compile(r"(?:19|20)\d\d")


def last_four_only(name: str) -> str:
    """An account's name with an account or card number in it cut to its
    last four digits: a bank may put the number in the name it gives, and
    only the last four are kept here, as with the number itself. A year, a
    range of years and a date are part of the name."""

    def cut(found):
        groups = re.split(r"[ \-]", found.group())
        if len(groups) > 1 and all(_YEAR.fullmatch(g) for g in groups):
            return found.group()
        return "…" + re.sub(r"\D", "", found.group())[-4:]

    return _LONG_NUMBER.sub(cut, name)
