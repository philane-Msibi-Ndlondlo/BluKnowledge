from uuid import uuid4

from sqlalchemy.orm import Session

from app.database.models import AuditRecord
from app.security.context import AuthContext


def record_audit(
    session: Session,
    context: AuthContext,
    operation: str,
    resource_type: str,
    resource_id: str,
    details: dict | None = None,
) -> AuditRecord:
    record = AuditRecord(
        id=str(uuid4()),
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        operation=operation,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details or {},
    )
    session.add(record)
    return record
