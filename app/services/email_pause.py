"""The company-wide pause of an automatic email (#1680).

One settings row per kind, "true" while it is paused. A pause changes no
other setting and no customer: taking it off leaves everything as it was.
The runs in app/services/collections.py and the collection letters in
app/routes/reports/receivables.py ask is_paused() as each email is about to
go, so a pause pressed in the middle of a run stops the rest of it.

What a person sends to one customer on purpose (Remind now, an invoice's
Email) is not an automatic email and is never held by a pause.
"""

from sqlalchemy.orm import Session

from app.models.settings import Settings
from app.services.settings_service import set_setting

REMINDERS = "reminders"
STATEMENTS = "statements"
LETTERS = "letters"

LABELS = {
    REMINDERS: "Payment reminders",
    STATEMENTS: "Monthly statements",
    LETTERS: "Collection letters",
}
PAUSE_SETTINGS = {kind: f"auto_email_pause_{kind}" for kind in LABELS}

# Emailed pay stubs (#1950) have a pause of the same kind, kept the same
# way, but they are not one of the customer emails above: the Automatic
# Emails page lists what customers are sent and is open to a bookkeeper,
# and payroll is an administrator's. The pause is under Settings, Pay Stub
# Emails, and app/services/stub_emails.py asks is_paused() before each one.
PAY_STUBS = "pay_stubs"
PAUSE_SETTINGS[PAY_STUBS] = f"auto_email_pause_{PAY_STUBS}"


class EmailPaused(Exception):
    """A run of a kind that is paused. ``message`` is the sentence for the
    screen; the routes answer with that and nothing else."""

    def __init__(self, kind: str):
        self.kind = kind
        self.message = (
            f"{LABELS[kind]} are paused, so none were sent. Resume them on the "
            "Automatic Emails page (Settings, Email), then try again."
        )
        super().__init__(self.message)


def is_paused(db: Session, kind: str) -> bool:
    """Asked of the database each time, by column: a row this session has
    already read would answer with the value it had then."""
    row = db.query(Settings.value).filter(Settings.key == PAUSE_SETTINGS[kind]).first()
    return bool(row) and (row[0] or "").strip().lower() == "true"


def set_paused(db: Session, kind: str, paused: bool) -> None:
    """The caller commits."""
    set_setting(db, PAUSE_SETTINGS[kind], "true" if paused else "false")


def stopped_line(kind: str) -> str:
    """What a run says of the emails it had left when the pause came."""
    return f"{LABELS[kind]} were paused during the send, so the rest were not sent."
