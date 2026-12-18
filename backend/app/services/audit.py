import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditDecision, AuditLog


async def record_audit(
    session: AsyncSession,
    *,
    actor_user_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    decision: AuditDecision,
    entity_id: str | None = None,
    resident_id: uuid.UUID | None = None,
    reason: str | None = None,
    request_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = False,
) -> None:
    """Append an audit row. Denials are committed immediately (commit=True) so they survive the
    request's rollback when the error propagates."""
    session.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            resident_id=resident_id,
            decision=decision,
            reason=reason,
            request_id=request_id,
            metadata_=metadata or {},
        )
    )
    if commit:
        await session.commit()
    else:
        await session.flush()
