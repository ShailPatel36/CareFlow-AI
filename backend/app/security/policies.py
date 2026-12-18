"""Role-based access control. Pure query logic, no FastAPI imports, so agents/tools reuse it.

Resident visibility per role:
  admin, coordinator -> all residents
  family             -> residents linked via resident_family_links
  caregiver          -> residents with a scheduled/completed assignment for this caregiver
  transport_staff    -> residents booked on runs this user drives
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import Select, false, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AssignmentStatus,
    Caregiver,
    CaregiverAssignment,
    ResidentFamilyLink,
    Role,
    TransportBooking,
    TransportRun,
    User,
)

STAFF_WIDE_ROLES: frozenset[Role] = frozenset({Role.ADMIN, Role.COORDINATOR})


def has_role(user: User, roles: Iterable[Role]) -> bool:
    return user.role in set(roles)


def accessible_resident_ids_query(user: User) -> Select[uuid.UUID] | None:
    """SELECT of resident ids the user may see, or None meaning 'all residents'."""
    if user.role in STAFF_WIDE_ROLES:
        return None
    if user.role is Role.FAMILY:
        return select(ResidentFamilyLink.resident_id).where(ResidentFamilyLink.user_id == user.id)
    if user.role is Role.CAREGIVER:
        return (
            select(CaregiverAssignment.resident_id)
            .join(Caregiver, Caregiver.id == CaregiverAssignment.caregiver_id)
            .where(
                Caregiver.user_id == user.id,
                CaregiverAssignment.status != AssignmentStatus.CANCELLED,
            )
        )
    if user.role is Role.TRANSPORT_STAFF:
        return (
            select(TransportBooking.resident_id)
            .join(TransportRun, TransportRun.id == TransportBooking.run_id)
            .where(TransportRun.driver_user_id == user.id)
        )
    # Unknown role: deny by default.
    return select(ResidentFamilyLink.resident_id).where(false())


async def can_access_resident(session: AsyncSession, user: User, resident_id: uuid.UUID) -> bool:
    q = accessible_resident_ids_query(user)
    if q is None:
        return True
    subq = q.subquery()
    found = await session.scalar(select(subq.c[0]).where(subq.c[0] == resident_id).limit(1))
    return found is not None
