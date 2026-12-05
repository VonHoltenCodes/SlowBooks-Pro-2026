#!/usr/bin/env python3
"""
End every sign-in to the company in DATABASE_URL.

Run it after the books were put back by hand (a database dump loaded with
psql, or a company file copied back) while the app was stopped, before the
app starts again. Restoring from Settings does this on its own.

Usage:
    python3 scripts/end_sign_ins.py

It writes a new restore mark into the books, so every sign-in made before
is signed out at its next request and people sign in again against the
users the books now hold.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def main() -> int:
    from app.services.auth import end_sign_ins_after_restore

    # The company keeps the id it has in the books: sign-ins made after
    # this are this company's.
    end_sign_ins_after_restore(None)
    print("Every sign-in to this company has ended; people sign in again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
