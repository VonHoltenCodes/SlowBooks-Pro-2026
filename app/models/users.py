# ============================================================================
# Users — the principal model (Server Edition).
#
# One row per person who can sign in. Single-operator installs have
# exactly one admin row (backfilled from the legacy settings-table
# password hash on first login after upgrade) and never see a username
# field. Roles are stored now, enforced by the RBAC layer.
# ============================================================================

from datetime import datetime, timezone

from sqlalchemy import Index, Date, Boolean, Column, Integer, String

from sqlalchemy import false as sa_false
from app.database import Base
from app.models.column_types import UtcNaive


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


ROLE_ADMIN = "admin"
ROLE_BOOKKEEPER = "bookkeeper"
ROLE_READONLY = "readonly"
# An outside accountant's sign-in (#340): reads everything, the audit log
# included, and writes journal entries only (posts them, voids its own).
ROLE_ACCOUNTANT = "accountant"
VALID_ROLES = (ROLE_ADMIN, ROLE_BOOKKEEPER, ROLE_ACCOUNTANT, ROLE_READONLY)


def is_known_role(role) -> bool:
    """Whether ``role`` is one this version defines. A value it does not
    know (a file edited by hand, or one a newer version wrote) is refused
    everything: no role's access is guessed for it (#1935)."""
    return isinstance(role, str) and role in VALID_ROLES


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    # Stored lowercase; lookups lowercase their input.
    username = Column(String(100), unique=True, nullable=False, index=True)
    display_name = Column(String(200), nullable=False, default="")
    password_hash = Column(String(512), nullable=False)
    auth_source = Column(
        String(10), nullable=False, default="local", server_default="local"
    )
    oidc_issuer = Column(String(512))
    oidc_subject = Column(String(255))
    __table_args__ = (
        Index("uq_users_oidc", "oidc_issuer", "oidc_subject", unique=True),
    )
    role = Column(String(20), nullable=False, default=ROLE_ADMIN)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(UtcNaive, default=_utcnow, nullable=False)
    last_login_at = Column(UtcNaive, nullable=True)
    # An invited sign-in (#345): the one-time password must be replaced at
    # the first sign-in, and the sign-in can end on a day.
    must_change_password = Column(
        Boolean, nullable=False, default=False, server_default=sa_false()
    )
    expires_on = Column(Date, nullable=True)
    # Revocable sessions: a sign-in records this number; every request
    # re-reads the row and signs the session out when the two differ. Bumped
    # on deactivation, a role change, and a password change/reset, so those
    # end the user's existing sessions at once instead of waiting for the
    # idle timeout — the signed cookie is no longer trusted on its own.
    session_version = Column(Integer, nullable=False, default=0, server_default="0")
    # Hide donor identity (#1969), for a Read-only user: as the same box on
    # an API token (app/services/donor_privacy.py). On any other role the
    # column gives nothing.
    hide_donor_identity = Column(
        Boolean, nullable=False, default=False, server_default=sa_false()
    )
    # Can run payroll (#2010), for a Bookkeeper: what the same box on an API
    # token reaches (app.main, _is_token_payroll_route). On any other role
    # the column gives nothing; see runs_payroll below.
    allow_payroll = Column(
        Boolean, nullable=False, default=False, server_default=sa_false()
    )

    @property
    def runs_payroll(self) -> bool:
        """What the gate honors: the box, on an active Bookkeeper."""
        return bool(
            self.is_active and self.role == ROLE_BOOKKEEPER and self.allow_payroll
        )
