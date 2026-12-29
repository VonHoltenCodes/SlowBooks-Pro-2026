# ============================================================================
# Audit Log Routes — read-only viewer for audit trail
# ============================================================================

from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import func as sqlfunc

from app.database import get_db
from app.models.audit import AuditLog
from app.routes._roles import is_admin
from app.schemas.audit import AuditLogResponse
from app.services.audit_redaction import without_hr_rows

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("", response_model=list[AuditLogResponse])
def list_audit_logs(
    request: Request,
    table_name: str = None,
    action: str = None,
    record_id: int = None,
    start_date: date = None,
    end_date: date = None,
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    # an employee's or a pay run's snapshot is an administrator's to read,
    # as the record itself is
    if not is_admin(request):
        q = without_hr_rows(q, AuditLog.table_name)
    if table_name:
        q = q.filter(AuditLog.table_name == table_name)
    if action:
        q = q.filter(AuditLog.action == action)
    if record_id:
        q = q.filter(AuditLog.record_id == record_id)
    if start_date:
        q = q.filter(sqlfunc.date(AuditLog.timestamp) >= start_date)
    if end_date:
        q = q.filter(sqlfunc.date(AuditLog.timestamp) <= end_date)
    # rows written before 2.24.0 carry hashes and secret settings in their
    # snapshots: redacted on the way out (NEW-148)
    from app.services.audit_redaction import redact_row, secret_setting_ids

    secret = secret_setting_ids(db)
    return [
        redact_row(row, secret)
        for row in q.order_by(AuditLog.timestamp.desc()).offset(offset).limit(limit)
    ]


@router.get("/tables")
def list_audited_tables(request: Request, db: Session = Depends(get_db)):
    """Get list of tables that have audit entries."""
    q = db.query(AuditLog.table_name)
    if not is_admin(request):
        q = without_hr_rows(q, AuditLog.table_name)
    tables = q.distinct().order_by(AuditLog.table_name).all()
    return [t[0] for t in tables]
