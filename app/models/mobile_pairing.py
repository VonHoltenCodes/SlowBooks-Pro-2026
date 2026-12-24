"""Company-local, single-use grants and the device tokens they issue."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from app.database import Base


class MobilePairing(Base):
    __tablename__ = "mobile_pairings"

    id = Column(String(32), primary_key=True)
    # Same secret-column name as ApiToken, redacted by the audit service.
    token_hash = Column(String(64), unique=True, nullable=False)
    device_name = Column(String(60), nullable=False)
    company_file = Column(String(512), nullable=False)
    origin = Column(String(512), nullable=False)
    restore_mark = Column(String(64), nullable=True)
    created_by = Column(String(100), nullable=False)
    created_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    consumed_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    token_id = Column(Integer, ForeignKey("api_tokens.id"), unique=True, nullable=True)
