"""Lock a finished PDF with a password (#1950): AES-256.

The pages are not made or changed here. The PDF arrives complete, as the
printing code made it, and is written out again with the standard PDF
encryption added: every page's content stream, font and image is carried
over as it was, and a reader that is given the password shows the same
pages. Nothing is written to disk.

pypdf does the writing and takes its AES from the `cryptography` package
the app already requires. The file opens with the one password given (the
PDF "user" password). The PDF "owner" password, which would open it too, is
random, made here and kept nowhere.

The password is the caller's secret: it is not logged, and an error from
here never repeats it.
"""

from __future__ import annotations

import io
import secrets

ALGORITHM = "AES-256"


class PdfLockError(Exception):
    """The PDF could not be locked. The message names no password."""


def lock_pdf(pdf: bytes, password: str) -> bytes:
    """`pdf` again, encrypted so that it opens only with `password`."""
    if not password:
        raise PdfLockError("A PDF is not locked with an empty password.")
    try:
        from pypdf import PdfReader, PdfWriter

        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
        writer.encrypt(
            user_password=password,
            owner_password=secrets.token_urlsafe(32),
            algorithm=ALGORITHM,
        )
        out = io.BytesIO()
        writer.write(out)
    except Exception as exc:
        # never the exception's own text on the way out: a library could
        # put its arguments in it
        raise PdfLockError(
            f"The PDF could not be locked ({type(exc).__name__})."
        ) from None
    return out.getvalue()
