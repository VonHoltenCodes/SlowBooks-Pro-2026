"""Permanent provenance of financial photographs in the company file."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, func

from app.database import Base


class AuditEvidence(Base):
    __tablename__ = "audit_evidence"
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(Integer, primary_key=True)
    stored_file_id = Column(
        Integer,
        ForeignKey("stored_files.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    attachment_id = Column(Integer, nullable=False)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(Integer, nullable=False)
    filename = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=False)
    sha256 = Column(String(64), nullable=False)
    size = Column(Integer, nullable=False)
    uploaded_at = Column(DateTime(timezone=True), nullable=False)
    recorded_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    actor = Column(String(255), nullable=False)
