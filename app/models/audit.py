# ============================================================================
# Audit Log — automatic logging of all create/update/delete operations
# Infrastructure A: SQLAlchemy after_flush event listener → audit_log table
# ============================================================================

from sqlalchemy import Column, Integer, String, DateTime, event, func
from sqlalchemy.dialects.postgresql import JSON

from app.database import Base


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    table_name = Column(String(100), nullable=False, index=True)
    record_id = Column(Integer, nullable=False, index=True)
    action = Column(String(10), nullable=False, index=True)  # INSERT, UPDATE, DELETE
    old_values = Column(JSON, nullable=True)
    new_values = Column(JSON, nullable=True)
    changed_fields = Column(JSON, nullable=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    source = Column(String(100), nullable=True)  # e.g. "api", "system"
    # Server Edition: which user made the change (NULL on pre-multi-user
    # rows and system-originated writes)
    username = Column(String(100), nullable=True, index=True)
    # Which save wrote the row (2.33.1): every row one request writes, or
    # one commit outside a request, carries the same random id, so a
    # record's Activity shows one save as one entry however long it took.
    # NULL on rows written before 2.33.1 (Activity groups those by the
    # clock, as it always did). Nothing filters on it, so no index.
    save_id = Column(String(32), nullable=True)


@event.listens_for(AuditLog, "load")
@event.listens_for(AuditLog, "refresh")
def _row_for_reader(target, context, *_):
    """A reader without payroll access reads job labor in a snapshot
    without the employee's rate (2.34.1): see audit_redaction.row_for_reader."""
    from app.services.audit_redaction import row_for_reader

    row_for_reader(context.session, target)
