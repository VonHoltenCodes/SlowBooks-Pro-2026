# ============================================================================
# Email Service — SMTP wrapper for sending invoices/documents
# Feature 8: Infrastructure B (smtplib + email.mime)
# ============================================================================

import html
import logging
import re
import smtplib
import ssl
import time
import traceback
from email.utils import getaddresses, parseaddr
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from pathlib import Path

from contextvars import ContextVar

from jinja2 import Environment, FileSystemLoader, Undefined
from sqlalchemy.orm import Session

from app.models.email_log import EmailLog
from app.models.settings import Settings

logger = logging.getLogger(__name__)

TEMPLATE_DIR = Path(__file__).parent.parent / "templates"
_jinja_env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)


def _get_smtp_settings(db: Session) -> dict:
    """Load SMTP settings from the settings table."""
    keys = [
        "smtp_host",
        "smtp_port",
        "smtp_user",
        "smtp_password",
        "smtp_from_email",
        "smtp_from_name",
        "smtp_use_tls",
        "smtp_always_cc",
        "smtp_always_bcc",
        "email_safe_mode_enabled",
        "email_safe_mode_redirect_to",
        "email_auth",
    ]
    from app.services.settings_service import _maybe_decrypt

    rows = db.query(Settings).filter(Settings.key.in_(keys)).all()
    settings = {r.key: _maybe_decrypt(r.key, r.value) for r in rows}
    return settings


# Caps on one Cc or Bcc field. 254 is the longest address RFC 5321 lets
# through; 50 copies is past any real send and keeps a pasted mailing list
# from going out as one mail (2.30.0 gate, check 20).
MAX_ADDRESSES = 50
MAX_ADDRESS_LENGTH = 254


# An address the SMTP envelope will take: ASCII local@domain, no spaces or
# header punctuation. A display name is accepted on input and dropped.
_ADDR_SPEC = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+@[A-Za-z0-9.-]+$")
# The log columns are String(500); a pasted list longer than that is cut
# there so the send's own log row can never fail the insert on PostgreSQL.
LOG_ADDRESSES_MAX = 500


# One entry of a typed list: a quoted display name may hold a comma, so the
# split respects quotes. ("Smith, Bob" <bob@x.com>, carol@x.com)
_ENTRY = re.compile(r'(?:"[^"]*"|[^,])+')


def parse_addresses(value) -> tuple:
    """(kept, rejected): ``value`` is a comma- or semicolon-separated string,
    or a list, of addresses, each possibly with a display name. Kept entries
    are bare addr-specs, deduplicated without regard to case, in order;
    rejected ones are the entries that are not an address (non-ASCII,
    malformed, or text left over from a header-injection attempt)."""
    if not value:
        return [], []
    pieces = [value] if isinstance(value, str) else [str(v or "") for v in value]
    entries = []
    for piece in pieces:
        # a semicolon is a separator to the people typing it; a CR/LF can
        # only be an injection attempt, and what it carried is not an address
        piece = piece.replace("\r", " ").replace("\n", " ").replace(";", ",")
        entries.extend(" ".join(e.split()) for e in _ENTRY.findall(piece))
    kept, rejected, seen = [], [], set()
    for entry in entries:
        if not entry:
            continue
        parsed = getaddresses([entry])
        addr = parsed[0][1].strip() if len(parsed) == 1 else ""
        if not _ADDR_SPEC.fullmatch(addr):
            rejected.append(entry)
            continue
        if addr.lower() in seen:
            continue
        seen.add(addr.lower())
        kept.append(addr)
    return kept, rejected


def clean_addresses(value, label: str = "address") -> list:
    """The usable addresses in ``value`` (see parse_addresses), in order,
    duplicates and anything that is not an address dropped.

    Raises ValueError, worded for the operator, when the field holds more
    than MAX_ADDRESSES or an address longer than MAX_ADDRESS_LENGTH;
    ``label`` names the field in that sentence ("Cc", "Bcc")."""
    kept = parse_addresses(value)[0]
    for addr in kept:
        if len(addr) > MAX_ADDRESS_LENGTH:
            raise ValueError(
                f"A {label} address is too long: an email address is at most "
                f"{MAX_ADDRESS_LENGTH} characters."
            )
    if len(kept) > MAX_ADDRESSES:
        raise ValueError(
            f"Too many {label} addresses: at most {MAX_ADDRESSES} on one email."
        )
    return kept


def copy_lists(smtp: dict, cc=None, bcc=None) -> tuple:
    """The Cc and Bcc lists a send carries: the typed copies merged with the
    always-copy settings, each list cleaned once more so an address both
    typed and in Settings is copied once (sb-qa, #611) and the caps apply to
    the merged list, not the typed one alone (W-52, 2.31.0 gate). Raises
    ValueError in a sentence naming the field and the limit; a route asks
    before it renders anything and answers 400 with that sentence."""
    cc_list = clean_addresses(
        clean_addresses(cc, "Cc")
        + clean_addresses(smtp.get("smtp_always_cc", ""), "Cc"),
        "Cc",
    )
    bcc_list = clean_addresses(
        clean_addresses(bcc, "Bcc")
        + clean_addresses(smtp.get("smtp_always_bcc", ""), "Bcc"),
        "Bcc",
    )
    return cc_list, bcc_list


def bad_addresses(value) -> list:
    """The pieces of ``value`` that cannot be sent to, for an error message."""
    return parse_addresses(value)[1]


def _clip(text, limit: int = LOG_ADDRESSES_MAX):
    if text is None or len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _without(addresses: list, taken: list) -> list:
    """``addresses`` minus any already in ``taken`` (case-insensitive)."""
    lower = {a.lower() for a in taken}
    return [a for a in addresses if a.lower() not in lower]


# -- Test mode (#1556) ---------------------------------------------------------
# Settings `email_safe_mode_enabled` / `email_safe_mode_redirect_to`: while it
# is on, every email goes to the one test address instead of the recipient,
# with no copies. The subject and the top of the message say who it was for.

TEST_MODE_NO_ADDRESS = (
    "Test mode is on with no test address, so nothing was sent. Type a test "
    "address under Settings, Email (SMTP), or turn test mode off."
)
# the email log's subject column is String(500)
SUBJECT_MAX = 500
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _test_address(smtp: dict):
    """None while test mode is off; else the test address, or "" when the
    setting holds none that can be sent to (every send is then refused)."""
    if (smtp.get("email_safe_mode_enabled") or "").strip().lower() != "true":
        return None
    address = _header_text(smtp.get("email_safe_mode_redirect_to") or "")
    if len(address) > MAX_ADDRESS_LENGTH or not _ADDR_SPEC.fullmatch(address):
        return ""
    return address


def email_test_address(db: Session):
    """The address every email goes to while test mode is on, "" when it
    is on with no usable address, None while it is off."""
    return _test_address(_get_smtp_settings(db))


def email_test_note(db: Session, many: bool = False) -> str:
    """What the answer to a send says while test mode is on, else ""."""
    address = email_test_address(db)
    if address is None:
        return ""
    if not address:
        return TEST_MODE_NO_ADDRESS
    if many:
        return (
            f"Test mode is on: these emails went to {address}, not to the "
            "recipients."
        )
    return f"Test mode is on: it went to {address}, not to the recipient."


def _header_text(text: str) -> str:
    """One line of text for a header: no CR, LF or other control
    characters, runs of spaces made one."""
    return " ".join(_CONTROL.sub(" ", text or "").split())


def _copy_text(value) -> str:
    """Typed copies (a list or a comma-separated string) as one line."""
    if not value:
        return ""
    if isinstance(value, str):
        return _header_text(value)
    return _header_text(", ".join(str(v or "") for v in value))


def email_test_subject(intended_to: str, subject: str) -> str:
    """The subject a test-mode send goes out with: who it was for, then
    the subject. Header-safe and at most SUBJECT_MAX characters."""
    who = _cut(_header_text(intended_to), MAX_ADDRESS_LENGTH) or "no recipient"
    return _cut(f"[Test mode, for {who}] {_header_text(subject)}".strip(), SUBJECT_MAX)


def _cut(text: str, limit: int) -> str:
    """``text`` at most ``limit`` characters, a cut one ending "..." (ASCII,
    so a subject that was plain ASCII stays so)."""
    return text if len(text) <= limit else text[: limit - 3] + "..."


_BODY_TAG = re.compile(r"<body\b[^>]*>", re.I)
_HTML_TAG = re.compile(r"<html\b[^>]*>", re.I)


def with_email_test_banner(
    html_body: str, test_address: str, to: str, cc: str = "", bcc: str = ""
) -> str:
    """The message with a note at the top saying who it was for and where
    it went. Inside <body> when the caller passed a whole document (the
    invoice email does), never in front of its <!DOCTYPE> or <html>. Inline
    styles: a mail program has none of the app's."""
    copies = "".join(
        f"; {label}: {html.escape(_clip(text, LOG_ADDRESSES_MAX))}"
        for label, text in (("Cc", cc), ("Bcc", bcc))
        if text
    )
    banner = (
        '<div style="background:#fff8db;border:1px solid #8a5a00;'
        "padding:10px 12px;margin:0 0 14px 0;font-family:Arial,sans-serif;"
        'font-size:13px;color:#4a3200;">'
        "<strong>SlowBooks Pro test mode:</strong> this email was for "
        f"{html.escape(_clip(_header_text(to), MAX_ADDRESS_LENGTH) or 'no recipient')}"
        f"{copies}. It was sent to {html.escape(test_address)} instead."
        "</div>"
    )
    body = html_body or ""
    for tag in (_BODY_TAG, _HTML_TAG):
        found = tag.search(body)
        if found:
            return body[: found.end()] + banner + body[found.end() :]
    return banner + body


def smtp_tls_context() -> ssl.SSLContext:
    """The context every TLS connection to the mail server is made with:
    the certificate verified against the system's (or, on the packaged Mac
    build, the bundled — app/tls_trust.py) authorities, the host name
    checked, TLS 1.2 at least. There is no setting that loosens it."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


# One socket wait, and the longest one whole reply may take. smtplib's
# timeout bounds each read, and a reply may run to any number of "250-…"
# lines: a server that sends one more often than the timeout would hold a
# send (and the request, or the batch, behind it) for as long as it liked.
_SOCKET_TIMEOUT = 30
_REPLY_TIMEOUT = 60


class _ReplyClock:
    """The reply stream smtplib reads lines from, each read given what is
    left of the reply's time."""

    def __init__(self, stream, sock, ends: float):
        self._stream, self._sock, self._ends = stream, sock, ends

    def readline(self, *args):
        left = self._ends - time.monotonic()
        if left <= 0:
            raise TimeoutError("timed out")
        self._sock.settimeout(min(_SOCKET_TIMEOUT, left))
        return self._stream.readline(*args)

    def close(self):
        self._stream.close()


_PLAIN_SMTP = smtplib.SMTP


class _ReplyBoundSMTP(_PLAIN_SMTP):
    """smtplib.SMTP with every reply, however many lines, bounded in time
    (_REPLY_TIMEOUT). A reply that runs over reads as a socket that timed
    out."""

    def getreply(self):
        if self.sock is None:
            return super().getreply()
        if self.file is None:
            self.file = self.sock.makefile("rb")
        stream = self.file
        self.file = _ReplyClock(stream, self.sock, time.monotonic() + _REPLY_TIMEOUT)
        try:
            return super().getreply()
        finally:
            # close() and starttls() drop the stream; otherwise it goes
            # back as it was, and the socket to its usual wait
            if self.file is not None:
                self.file = stream
            if self.sock is not None:
                try:
                    self.sock.settimeout(_SOCKET_TIMEOUT)
                except OSError:
                    pass


def _watch_body(server) -> None:
    """Sets `server.body_given` True once the whole message has been handed
    to the server: a connection lost after that may have delivered it.
    Works on whatever connection a send is made on (smtplib's data() sends
    the DATA command, then the message)."""
    send, data = getattr(server, "send", None), getattr(server, "data", None)
    if not (callable(send) and callable(data)):
        return
    sends = [None]

    def watched_send(s):
        send(s)
        if sends[0] is not None:
            sends[0] += 1
            if sends[0] == 2:
                server.body_given = True

    def watched_data(msg):
        sends[0] = 0
        try:
            return data(msg)
        finally:
            sends[0] = None

    try:
        server.body_given = False
        server.send, server.data = watched_send, watched_data
    except (AttributeError, TypeError):
        pass


# the commands that begin a step of a send, and the name the step is
# recorded under (EHLO and the HELO that follows a refused EHLO are one)
_STEPS = {
    "ehlo": "helo",
    "helo": "helo",
    "starttls": "starttls",
    "auth": "auth",
    "mail": "mail",
    "rcpt": "rcpt",
    "data": "data",
}


def _watch_steps(server) -> None:
    """Keeps `server.heard`: [the step of the send under way, the reply
    last read in it]. A server that greeted us and then ended the
    connection is said to have done that, at that step, and a refusal it
    gave there before it hung up is not lost. Works on whatever connection
    a send is made on, as _watch_body does."""
    putcmd, getreply = getattr(server, "putcmd", None), getattr(
        server, "getreply", None
    )
    if not (callable(putcmd) and callable(getreply)):
        return
    heard = ["", None]

    def watched_putcmd(cmd, *args, **kwargs):
        step = _STEPS.get(str(cmd).strip().lower())
        answering = heard[0] == "auth" and _reply_code(heard[1]) == 334
        if step and not answering:
            # (while the server waits for the rest of a sign-in, what is
            # sent is an answer to it, whatever it spells)
            if step != heard[0] or step not in ("helo", "auth"):
                # each command is judged by its own reply; a sign-in (one
                # method tried after another) and a greeting (EHLO, then
                # HELO) are each one step
                heard[1] = None
            heard[0] = step
        return putcmd(cmd, *args, **kwargs)

    def watched_getreply():
        reply = getreply()
        heard[1] = reply
        return reply

    try:
        server.heard = heard
        server.putcmd, server.getreply = watched_putcmd, watched_getreply
    except (AttributeError, TypeError):
        pass


def _reply_code(reply):
    if isinstance(reply, tuple) and reply and isinstance(reply[0], int):
        return reply[0]
    return None


def _heard(server):
    """(step, last reply) as _watch_steps kept them, or ("", None)."""
    heard = getattr(server, "heard", None)
    if isinstance(heard, list) and len(heard) == 2 and isinstance(heard[0], str):
        return heard[0], heard[1]
    return "", None


def _connect(host: str, port: int):
    """The connection a send is made on. smtplib.SMTP is looked up when
    called, so whatever stands in for it is used as it is."""
    made = smtplib.SMTP
    if made is _PLAIN_SMTP:
        made = _ReplyBoundSMTP
    return made(host, port, timeout=_SOCKET_TIMEOUT)


def _secure(server: smtplib.SMTP, host: str) -> None:
    """EHLO → STARTTLS (verified) → EHLO, before anything else is said.

    Raises MailTLSError when the server offers no STARTTLS or the
    handshake or the certificate check fails; the caller then closes the
    socket, so neither the login nor the message is ever sent."""
    from app.services.email_errors import (
        MailTLSError,
        no_starttls_text,
        starttls_refused,
        tls_failure_text,
    )

    server.ehlo_or_helo_if_needed()
    if not server.has_extn("starttls"):
        logger.warning("Mail server %s did not offer STARTTLS; nothing sent", host)
        raise MailTLSError(no_starttls_text(host))
    try:
        server.starttls(context=smtp_tls_context())
    except ssl.SSLError as e:
        # the raw OpenSSL reason, for whoever reads the server log; the
        # password is not in it (nothing about the login exists yet)
        logger.warning(
            "TLS to mail server %s failed (nothing sent): %s: %s",
            host,
            type(e).__name__,
            getattr(e, "verify_message", None) or e,
        )
        raise MailTLSError(tls_failure_text(e, host)) from e
    except smtplib.SMTPResponseException as e:
        # the reply code alone for the server log; the reply itself is kept
        # on the email log row, an administrator's
        logger.warning("Mail server %s refused STARTTLS (%s)", host, e.smtp_code)
        raise starttls_refused(e, host) from e
    server.ehlo()


def send_email(
    db: Session,
    to_email: str,
    subject: str,
    html_body: str,
    attachment_bytes: bytes = None,
    attachment_name: str = None,
    entity_type: str = None,
    entity_id: int = None,
    cc=None,
    bcc=None,
    always_copies: bool = True,
) -> bool:
    """Send an email via SMTP. Returns True on success.

    ``cc`` and ``bcc`` are addresses (list, or a comma-separated string)
    copied on this one send. Settings ``smtp_always_cc`` /
    ``smtp_always_bcc`` are added to every send (#611), so batch sends
    (statements, collection letters, acknowledgments) carry them too. Cc
    goes in the headers; Bcc is envelope-only and never written as a
    header, which is the whole point of a blind copy.

    ``always_copies`` False leaves those two settings out of this send: an
    employee's pay stub (#1950) goes to the employee and to nobody else.
    """
    smtp = _get_smtp_settings(db)
    if not always_copies:
        smtp = {**smtp, "smtp_always_cc": "", "smtp_always_bcc": ""}

    host = smtp.get("smtp_host", "")
    port = int(smtp.get("smtp_port", "587"))
    user = smtp.get("smtp_user", "")
    password = smtp.get("smtp_password", "")
    from_email = smtp.get("smtp_from_email", user)
    from_name = smtp.get("smtp_from_name", "SlowBooks Pro")
    from_email = (from_email or "").replace("\r", "").replace("\n", "")
    from_name = (from_name or "").replace("\r", "").replace("\n", "")
    use_tls = smtp.get("smtp_use_tls", "true").lower() == "true"
    test_address = _test_address(smtp)
    method = (smtp.get("email_auth") or "password").lower()
    oauth = method in ("google", "microsoft")
    if oauth and not from_email.strip():
        # A Google or Microsoft sign-in sends as the signed-in mailbox: an
        # empty From Email (a Save that posted the box before the page knew
        # the sign-in had filled it) falls back to that account rather than
        # failing every send as not set up. A password setup still needs it.
        from app.services import email_oauth
        from app.services.settings_service import get_setting_raw

        account = (get_setting_raw(db, email_oauth.K_ACCOUNT) or "").strip() or user
        from_email = (account or "").replace("\r", "").replace("\n", "")

    # Sanitize email headers to prevent injection
    to_email = (to_email or "").replace("\r", "").replace("\n", "").strip()
    subject = (subject or "").replace("\r", "").replace("\n", " ").strip()

    # Test mode (#1556): every email goes to the one test address, with no
    # copies; the subject and the top of the message say who it was for.
    # On with no usable address, nothing is sent.
    if test_address is not None:
        from app.services.email_errors import MailLocalError, stored_text

        if not test_address:
            log = EmailLog(
                entity_type=entity_type or "",
                entity_id=entity_id or 0,
                recipient=to_email,
                subject=subject,
                status="failed",
                error_message=stored_text(
                    MailLocalError("testmode", "no-address", TEST_MODE_NO_ADDRESS)
                ),
            )
            db.add(log)
            db.commit()
            return False
        intended = (to_email, _copy_text(cc), _copy_text(bcc))
        to_email, cc, bcc = test_address, None, None
        smtp = {**smtp, "smtp_always_cc": "", "smtp_always_bcc": ""}
        subject = email_test_subject(intended[0], subject)
        html_body = with_email_test_banner(html_body, test_address, *intended)
    # Routes taking typed copies check them first and answer 400; a list
    # over the cap reaching here (an always-copy setting, a caller that did
    # not check) is a failed send with the reason logged, never a crash.
    from app.services.email_errors import (
        MailLocalError,
        MailTLSError,
        RecipientsPartlyRefused,
        address_letters_error,
        host_name_error,
        sign_in_letters_error,
        stored_text,
    )

    try:
        cc_list, bcc_list = copy_lists(smtp, cc, bcc)
    except ValueError as e:
        log = EmailLog(
            entity_type=entity_type or "",
            entity_id=entity_id or 0,
            recipient=to_email,
            subject=subject,
            status="failed",
            # copy_lists' own sentence (which field, and the limit)
            error_message=stored_text(str(e)),
        )
        db.add(log)
        db.commit()
        return False
    # An address already receiving the mail is not copied on it again.
    cc_list = _without(cc_list, [to_email])
    bcc_list = _without(bcc_list, [to_email] + cc_list)
    cc_text = ", ".join(cc_list) or None
    bcc_text = ", ".join(bcc_list) or None
    log_cc, log_bcc = _clip(cc_text), _clip(bcc_text)

    if not host or not from_email:
        log = EmailLog(
            entity_type=entity_type or "",
            entity_id=entity_id or 0,
            recipient=to_email,
            cc=log_cc,
            bcc=log_bcc,
            subject=subject,
            status="failed",
            error_message=stored_text("SMTP not configured", stage="setup"),
        )
        db.add(log)
        db.commit()
        return False

    msg = MIMEMultipart()
    msg["From"] = f"{from_name} <{from_email}>"
    msg["To"] = to_email
    if cc_list:
        msg["Cc"] = cc_text
    msg["Subject"] = subject
    msg.attach(MIMEText(html_body, "html"))

    if attachment_bytes and attachment_name:
        subtype = "pdf" if attachment_name.lower().endswith(".pdf") else "octet-stream"
        part = MIMEApplication(attachment_bytes, subtype, Name=attachment_name)
        # add_header encodes a name with accents or other letters the RFC
        # 2231 way (filename*=utf-8''…). Setting the header as one string
        # sent "Statement_Łódź Signs.pdf" as an encoded-word covering the
        # whole value, which mail programs don't read as an attachment name.
        part.add_header("Content-Disposition", "attachment", filename=attachment_name)
        msg.attach(part)

    server = None
    signed_in = False
    try:
        # An SMTP envelope is ASCII: smtplib would fail on such an address
        # part-way through the conversation with a codec error. Said
        # before anything is sent, naming the address.
        unsendable = [
            a
            for a in [from_email, to_email] + cc_list + bcc_list
            if not (parseaddr(a)[1] or a).isascii()
        ]
        if unsendable:
            # each once (Test Email goes from and to one address)
            raise address_letters_error(list(dict.fromkeys(unsendable)))
        oauth_user = oauth_token = ""
        company_key = ""
        if oauth:
            from app import database
            from app.services import email_oauth

            company_key = (
                database.served_company() or database.started_company_file() or ""
            )
            if not email_oauth.host_allowed(host, method):
                oe = email_oauth.OAuthError("host", method)
                raise MailLocalError("oauth", oe.kind, oe.sentence()) from None
            try:
                oauth_user, oauth_token = email_oauth.access_token(db, company_key)
            except email_oauth.OAuthError as oe:
                raise MailLocalError("oauth", oe.kind, oe.sentence()) from None
        try:
            server = _connect(host, port)
        except UnicodeError:
            # a host no connection can be made to ("smtp..example.com": an
            # empty label), which Python reports as a codec error
            raise host_name_error() from None
        _watch_body(server)
        _watch_steps(server)
        if use_tls:
            # verified every time; a failure raises before the login below
            _secure(server, host)

        if not oauth and user and password:
            if not use_tls:
                server.ehlo_or_helo_if_needed()
                if not server.has_extn("auth") and server.has_extn("starttls"):
                    # sign-in is offered only after STARTTLS (Gmail on 587);
                    # say so rather than "SMTP AUTH extension not supported
                    # by server." (W-217). Nothing has been sent.
                    from app.services.email_errors import sign_in_needs_tls_text

                    raise MailTLSError(sign_in_needs_tls_text(host))
            try:
                server.login(user, password)
            except UnicodeEncodeError:
                # SMTP sign-in is ASCII: smtplib fails before it sends
                # anything, and its error names a character of the password
                raise sign_in_letters_error() from None
            signed_in = True

        if oauth:
            if not use_tls:
                raise MailLocalError(
                    "oauth",
                    "needs_tls",
                    "Signing in with Google or Microsoft needs STARTTLS. Turn on "
                    "Use TLS under Settings, Email.",
                )
            from app.services import email_oauth

            try:
                server.ehlo_or_helo_if_needed()
                server.auth(
                    "XOAUTH2",
                    email_oauth.XOAuth2(oauth_user, oauth_token),
                    initial_response_ok=True,
                )
            except smtplib.SMTPAuthenticationError as ae:
                words = (
                    ae.smtp_error.decode("utf-8", "replace")
                    if isinstance(ae.smtp_error, bytes)
                    else str(ae.smtp_error)
                )
                email_oauth.forget(company_key)
                if "smtpclientauthentication" in words.lower().replace(" ", ""):
                    oe = email_oauth.OAuthError("smtp_auth_off", method)
                else:
                    oe = email_oauth.OAuthError("refused", method, str(ae.smtp_code))
                raise MailLocalError("oauth", oe.kind, oe.sentence()) from None
            signed_in = True

        everyone = [to_email] + cc_list + bcc_list
        refused = server.sendmail(from_email, everyone, msg.as_string())
        if not isinstance(refused, dict):
            refused = {}
        # The server has taken the message (250 after its body): it is sent,
        # whatever happens at QUIT. A hang-up or a timeout there must not
        # turn a delivered email into a failed one that gets sent again.
        try:
            server.quit()
        except Exception:
            try:
                server.close()
            except Exception:
                pass
        server = None

        # sendmail() raises only when EVERY recipient is refused; the ones
        # refused among others come back in its answer
        turned_away = {str(a).lower() for a in refused}
        partly = None
        if refused:
            partly = RecipientsPartlyRefused(
                refused, [a for a in everyone if a.lower() not in turned_away]
            )
        if to_email.lower() in turned_away:
            # the person it was for did not get it: a failed send, though a
            # copy went out (the row and the sentence say both)
            raise partly

        log = EmailLog(
            entity_type=entity_type or "",
            entity_id=entity_id or 0,
            recipient=to_email,
            cc=log_cc,
            bcc=log_bcc,
            subject=subject,
            status="sent",
        )
        if partly is not None:
            # sent, with a copy the server refused: recorded on the row, so
            # the log never reads as if that address received it
            log.error_message = stored_text(partly)
        db.add(log)
        db.commit()
        return True

    except Exception as e:
        # how far the conversation had got, before anything more is said
        lost_at, last_reply = _heard(server)
        if server:
            try:
                if isinstance(e, MailTLSError):
                    server.close()  # say nothing more to an unverified server
                else:
                    server.quit()
            except Exception:
                pass
        if not isinstance(
            e,
            (
                smtplib.SMTPException,
                OSError,
                MailTLSError,
                MailLocalError,
                RecipientsPartlyRefused,
            ),
        ):
            # a fault of ours: its kind and where it was raised, for the
            # server log; never its text, which may quote what it was
            # working on
            logger.error(
                "Email send failed with %s at:\n%s",
                type(e).__name__,
                "".join(traceback.format_tb(e.__traceback__)),
            )
        log = EmailLog(
            entity_type=entity_type or "",
            entity_id=entity_id or 0,
            recipient=to_email,
            cc=log_cc,
            bcc=log_bcc,
            subject=subject,
            status="failed",
            # the stage tagged, then the server's reply as readable text
            # (or the plain cause), never str(e)
            error_message=stored_text(
                e,
                after_body=getattr(server, "body_given", False) is True,
                signed_in=signed_in,
                lost_at=lost_at,
                last_reply=last_reply,
            ),
        )
        db.add(log)
        db.commit()
        return False


def render_template_from_db(db: Session, template_name: str, context: dict) -> tuple:
    """Load template from DB, render with Jinja2 SandboxedEnvironment, fall back to file."""
    from app.models.email_templates import EmailTemplate

    tpl = db.query(EmailTemplate).filter(EmailTemplate.name == template_name).first()
    if tpl:
        env = template_env()
        subject = render_subject(env, tpl.subject_template, context)
        body = env.from_string(tpl.body_template).render(**context)
        return subject, body
    return None, None


def render_subject(env, subject_template: str, context: dict) -> str:
    """A subject is a header, not HTML: rendered in the same sandbox with
    autoescape off, so "Pike's Plumbing" reaches the Subject line as
    typed rather than as "Pike&#39;s Plumbing". The body keeps autoescape."""
    return env.overlay(autoescape=False).from_string(subject_template).render(**context)


def template_env():
    """The environment every operator-authored template is rendered in.

    autoescape=True so customer-supplied names / addresses / memo text
    injected via {{ }} can't break out of HTML context. Same rule WC3D
    applied to the file-loader Environment in commit ca6182f — keep both
    paths consistent. Sandboxed because the template text is operator-
    editable and must not reach back into Python objects through attribute
    access: it is given plain values only, and the sandbox reads nothing
    else (app/services/template_values.py).

    Shared by the send and by the template editor's preview, so a preview
    cannot render under different rules than the mail it is previewing.
    """
    from app.services.pdf_service import _format_currency, _format_date
    from app.services.template_values import PlainValuesSandbox

    env = PlainValuesSandbox(autoescape=True)
    env.filters["currency"] = _format_currency
    env.filters["fdate"] = _format_date
    return env


_recorded_blanks: "ContextVar[list | None]" = ContextVar(
    "recorded_blanks", default=None
)


class RecordingUndefined(Undefined):
    """Renders as nothing, like the default, and remembers that it did.

    A preview that renders a blank is the one outcome that tells its author
    nothing at all. `{{ config }}`, `{{ request }}` and a name the sandbox
    refuses all resolve to undefined and render as empty — so the operator
    sees a working template with a hole in it and no reason for the hole.

    The fix is NOT to make the preview strict. The preview must render under
    the same rules as the mail, or it is not a preview — so this behaves
    exactly like `Undefined` and only records.

    **The list lives in a ContextVar, not on the class.** The first version
    appended to a class attribute, which @skytech reproduced as cross-request
    contamination: `preview_template` is a sync `def`, so FastAPI runs it in a
    threadpool, and with sixteen concurrent previews three returned another
    request's variable names and two returned none of their own. Invisible on
    a desktop; Server Edition serves a LAN, and two bookkeepers previewing at
    once got each other's. anyio copies the context per task, so a ContextVar
    is isolated per request.

    **Only a RENDER is recorded.** `{% if pay_url %}` asks whether something
    is there; that is a guard doing its job, not a hole. Reporting it would
    flag the shipped default template on every preview, which is a false
    alarm and the fastest way to teach an operator to ignore the line.
    """

    def _record(self):
        seen = _recorded_blanks.get()
        if seen is None:
            return
        name = self._undefined_name or "a value"
        if name not in seen:
            seen.append(name)

    def __str__(self):  # noqa: D105 — Jinja renders through this
        self._record()
        return ""

    def __html__(self):
        self._record()
        return ""

    # A name the template counts or adds up is used as much as one it
    # prints: `{{ invoice.customer.invoices|length }}` reads 0 and says
    # nothing of why (2.34.1 gate). `{% if name %}` stays a guard.
    def __iter__(self):
        self._record()
        return iter(())

    def __len__(self):
        self._record()
        return 0


# Names a template MAY use that are simply absent for this particular
# invoice, as opposed to names no email template can ever use.
#
# @skytech, 2.12.1 gate: the preview banner said `pay_url` was "not available
# to an email template" while the hint line two inches above said it IS
# available, conditional on a payment provider. Two messages about one
# variable, disagreeing — which is the class this whole gate has been about,
# in the smallest possible form.
CONDITIONAL_TEMPLATE_NAMES = {
    "pay_url": (
        "only set when a payment provider is enabled — guard it with "
        "{% if pay_url %}"
    ),
}


def classify_blanks(names) -> dict:
    """Split recorded blanks into the two kinds an author needs told apart.

    `{{ config }}` can never work. `{{ pay_url }}` works and is not set for
    this invoice. Telling an operator the second is "not available" is wrong,
    and it contradicts the editor's own variable list.
    """
    unavailable, conditional = [], []
    for name in names:
        (conditional if name in CONDITIONAL_TEMPLATE_NAMES else unavailable).append(
            name
        )
    return {
        "unavailable": unavailable,
        "conditional": [
            {"name": n, "why": CONDITIONAL_TEMPLATE_NAMES[n]} for n in conditional
        ],
    }


def recording_template_env():
    """`template_env()` plus a per-request note of what rendered as nothing.

    Returns (env, seen). `seen` fills during render and belongs to this
    request only — the send path must not pay for this, and neither must
    another request.
    """
    env = template_env()
    seen: list[str] = []
    _recorded_blanks.set(seen)
    env.undefined = RecordingUndefined
    return env, seen


def invoice_email_label(invoice, company_settings: dict) -> str:
    """What the attached document is called in the email: Invoice, Pledge,
    Sales Receipt or Donation Receipt — the same literal face the PDF
    prints (donor_documents.invoice_doc_kind), never the vocabulary swap."""
    from app.services.donor_documents import document_label
    from app.services.terminology import terms_for

    return document_label(invoice, terms_for(company_settings))


def customer_facing_company(company_settings: dict) -> dict:
    """The company as a customer-facing email may name it (#679): secrets
    redacted, and `company_name` reading the display name when one is set,
    so a template saved before the setting existed, written as
    `{{ company.company_name }}`, says the trade name on an invoice email
    without the operator editing every saved template. The legal name stays
    under `legal_name`; the tax and payroll forms never use this."""
    from app.services.settings_service import redact_secrets

    company = dict(redact_secrets(company_settings))
    legal = company.get("company_name", "")
    company["legal_name"] = legal
    display = (company.get("display_name") or "").strip()
    if display:
        company["company_name"] = display
    return company


def invoice_email_context(invoice, company_settings: dict, pay_url: str = None) -> dict:
    """What a saved `invoice_email` template can reference.

    Kept in one place so the preview and the send cannot drift — the reason
    they could before is that there was no shared renderer at all.
    """
    from app.services.contacts import contact_variables
    from app.services.template_values import invoice_values
    from app.services.terminology import terms_for

    terms = terms_for(company_settings)
    # An invoice kept off online payment (#1295) is sent with no pay link,
    # whatever the caller built: checked here, where preview and send meet.
    if getattr(invoice, "no_online_payment", False):
        pay_url = None
    # a copy of its fields, never the record (template_values, rule 1)
    values = invoice_values(invoice)
    customer_name = invoice.customer.name if invoice.customer else terms("Customer")
    return {
        "invoice": values,
        "inv": values,  # the file template's name for it
        # GHSA-c3v4-f43f-4wqm. The `invoice_email` template is operator-
        # editable and, since #140, actually rendered — so `{{ company }}`
        # would dump every decrypted credential into an email addressed to
        # whoever the sender chooses. Redacted at the point the context is
        # built, so no caller can forget.
        "company": customer_facing_company(company_settings),
        "customer_name": customer_name,
        # the customer's contacts by name (#1959)
        **contact_variables(
            invoice.customer,
            "invoice",
            customer_name=customer_name,
            addressed_to=getattr(invoice, "contact_name", None),
        ),
        # Omitted rather than None when no provider is enabled. `{{ pay_url }}`
        # used to render the literal text "None" into a customer's email, and
        # `resolved_to_nothing` could not flag it because None is a real
        # value. Undefined renders as empty, is reported, and `{% if pay_url %}`
        # — which the shipped default uses — is still correctly falsy.
        # @skytech, 2.12.1 gate: the one gap the feature is shaped to catch
        # and structurally could not.
        **({"pay_url": pay_url} if pay_url else {}),
        "doc_label": invoice_email_label(invoice, company_settings),
        "terms": terms,
    }


def _note_paragraph(note: str) -> str:
    """The operator's own message, as an escaped paragraph.

    It is prepended to whatever body we end up with and is deliberately NOT
    a template variable. A `{{ note }}` a saved template can omit would drop
    the operator's message silently — the same failure class #140 is about,
    moved rather than fixed. @mdornich's call, and it is the right one:
    placement control is additive later, a silently dropped message is not.
    """
    import html as _html

    note = (note or "").strip()
    return f"<p>{_html.escape(note)}</p>\n" if note else ""


def render_invoice_email_parts(
    invoice,
    company_settings: dict,
    pay_url: str = None,
    note: str = None,
    db=None,
    subject: str = None,
) -> tuple[str, str]:
    """(subject, html_body) for an invoice email — the one renderer.

    Order, and the whole point of #140: **the template saved under Settings
    -> Email Templates is used if it exists.** Before this it was never
    loaded by anything; `render_template_from_db` existed and had exactly
    one caller, the donor acknowledgment. Editing `invoice_email` saved
    correctly and changed nothing about the email a customer received.

    The template is looked up by the fixed name `invoice_email`, never by
    the document's face. `invoice_email_label()` answers "Sales Receipt" or
    "Donation Receipt" for those kinds, so selecting on it would skip the
    saved template for every sales receipt — which is ordinary businesses,
    not only nonprofit installs (#140, third part).
    """
    ctx = invoice_email_context(invoice, company_settings, pay_url=pay_url)
    # The subject names the company as the seeded template does (2.31.5
    # gate, NEW-200 / C-1): a company that never loaded the default
    # templates sent "Invoice #1001" with no name.
    company_name = ctx["company"].get("company_name") or ""
    default_subject = f"{ctx['doc_label']} #{invoice.invoice_number}" + (
        f" from {company_name}" if company_name else ""
    )

    body = None
    tpl_subject = None
    if db is not None:
        try:
            tpl_subject, tpl_body = render_template_from_db(db, "invoice_email", ctx)
            if tpl_body:
                body = tpl_body
        except Exception:
            # A saved template with a bad expression must not stop the mail
            # going out; fall through to the built-in body.
            logger.exception("saved invoice_email template failed to render")

    if body is None:
        try:
            body = _jinja_env.get_template("invoice_email.html").render(**ctx)
        except Exception:
            body = _fallback_invoice_body(invoice, company_settings, ctx)

    return (subject or tpl_subject or default_subject), _note_paragraph(note) + body


def estimate_email_context(estimate, company_settings: dict) -> dict:
    """What a saved `estimate_email` template can reference (#957).

    The invoice context's shape, for an estimate: the preview and the send
    both build it here so they cannot drift. No `pay_url` — an estimate is
    not paid online.
    """
    from app.services.contacts import contact_variables
    from app.services.template_values import estimate_values
    from app.services.terminology import terms_for

    terms = terms_for(company_settings)
    # a copy of its fields, never the record (template_values, rule 1)
    values = estimate_values(estimate)
    customer_name = estimate.customer.name if estimate.customer else terms("Customer")
    return {
        "estimate": values,
        "est": values,  # the PDF template's name for it
        # GHSA-c3v4-f43f-4wqm: redacted here, never the raw settings.
        "company": customer_facing_company(company_settings),
        "customer_name": customer_name,
        # the customer's contacts by name (#1959)
        **contact_variables(
            estimate.customer,
            "estimate",
            customer_name=customer_name,
            addressed_to=getattr(estimate, "contact_name", None),
        ),
        # "Estimate" is a protected word in every vocabulary (construction
        # keeps it, as the PDF's title does); terms() is asked anyway so a
        # future vocabulary that renames it is honoured in one place.
        "doc_label": terms("Estimate"),
        "terms": terms,
    }


def render_estimate_email_parts(
    db, estimate, company_settings: dict, note: str = None
) -> tuple[str, str]:
    """(subject, html_body) for an estimate email (#957).

    The saved template named `estimate_email` under Settings -> Email
    Templates is used when one exists; otherwise, or when it fails to
    render, the fixed sentences estimates have sent since 2.31.11. The
    operator's note is prepended either way, as on an invoice.
    """
    import html as _html

    ctx = estimate_email_context(estimate, company_settings)
    company_name = (ctx["company"].get("company_name") or "").strip()
    default_subject = f"{ctx['doc_label']} #{estimate.estimate_number}" + (
        f" from {company_name}" if company_name else ""
    )

    body = None
    tpl_subject = None
    if db is not None:
        try:
            tpl_subject, tpl_body = render_template_from_db(db, "estimate_email", ctx)
            if tpl_body:
                body = tpl_body
        except Exception:
            # A saved template with a bad expression must not stop the mail
            # going out; fall through to the built-in sentences.
            logger.exception("saved estimate_email template failed to render")
            tpl_subject = None

    if body is None:
        body = (
            f"<p>Please find {_html.escape(ctx['doc_label'].lower())} "
            f"#{_html.escape(str(estimate.estimate_number))} attached.</p>"
        ) + (f"<p>{_html.escape(company_name)}</p>" if company_name else "")

    return (tpl_subject or default_subject), _note_paragraph(note) + body


def render_purchase_order_email_parts(
    po, company_settings: dict, note: str = None
) -> tuple[str, str]:
    """(subject, html_body) for a purchase order emailed to its vendor
    (#1231): the estimate's fixed sentences for a purchase order, with the
    operator's note on top. A purchase order has no saved template."""
    import html as _html

    company_name = (
        customer_facing_company(company_settings).get("company_name") or ""
    ).strip()
    subject = f"Purchase Order #{po.po_number}" + (
        f" from {company_name}" if company_name else ""
    )
    body = (
        f"<p>Please find purchase order #{_html.escape(str(po.po_number))} "
        "attached.</p>"
    ) + (f"<p>{_html.escape(company_name)}</p>" if company_name else "")
    return subject, _note_paragraph(note) + body


def render_invoice_email(
    invoice, company_settings: dict, pay_url: str = None, note: str = None, db=None
) -> str:
    """The HTML body alone. Kept because callers and tests use it."""
    return render_invoice_email_parts(
        invoice, company_settings, pay_url=pay_url, note=note, db=db
    )[1]


def _fallback_invoice_body(invoice, company_settings: dict, ctx: dict) -> str:
    """Last resort when neither a saved nor a file template renders.

    Escaped by hand because there is no Jinja autoescape on this path:
    customer and company names are user-controlled text.
    """
    import html as _html

    customer_name = _html.escape(ctx["customer_name"])
    company_name = _html.escape(
        company_settings.get("display_name")
        or company_settings.get("company_name", "Our Company")
    )
    invoice_number = _html.escape(str(invoice.invoice_number))
    doc_label = ctx["doc_label"]
    thanks = (
        "Thank you for your support."
        if ctx["terms"].is_nonprofit
        else "Thank you for your business."
    )
    return f"""<html><body>
        <p>Dear {customer_name},</p>
        <p>Please find attached {doc_label} #{invoice_number} for ${float(invoice.total):,.2f}.</p>
        <p>Payment is due by {invoice.due_date}.</p>
        <p>{thanks}</p>
        <p>{company_name}</p>
        </body></html>"""
