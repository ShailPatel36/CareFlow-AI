"""Resident read use cases. Every function authorizes before reading."""

import uuid
from collections.abc import Sequence
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.models import AuditDecision, Resident, User
from app.repositories import residents as repo
from app.schemas.residents import (
    ActivityReservationOut,
    AttendanceOut,
    CaregiverVisitOut,
    FamilyContact,
    MealPreferenceOut,
    MealReservationOut,
    ResidentDetail,
    ResidentSchedule,
    TransportBookingOut,
)
from app.security.policies import accessible_resident_ids_query, can_access_resident
from app.services.audit import record_audit

MAX_SCHEDULE_DAYS = 31


async def _authorize(
    session: AsyncSession, user: User, resident_id: uuid.UUID, action: str, request_id: str | None
) -> None:
    if not await can_access_resident(session, user, resident_id):
        await record_audit(
            session,
            actor_user_id=user.id,
            action=action,
            entity_type="resident",
            entity_id=str(resident_id),
            decision=AuditDecision.DENIED,
            reason=f"role {user.role.value} has no link to resident",
            request_id=request_id,
            commit=True,
        )
        # 404, not 403: don't confirm that a resident the user isn't linked to exists.
        # resident_id is deliberately *not* set on the audit row (FK would fail for unknown ids).
        raise NotFoundError("Resident not found")


async def list_for_user(
    session: AsyncSession, user: User, search: str | None, limit: int, offset: int
) -> Sequence[Resident]:
    return await repo.list_residents(
        session, accessible_resident_ids_query(user), search, limit, offset
    )


async def get_detail(
    session: AsyncSession, user: User, resident_id: uuid.UUID, request_id: str | None
) -> ResidentDetail:
    await _authorize(session, user, resident_id, "resident.read", request_id)
    resident = await repo.get_resident_with_links(session, resident_id)
    if resident is None:
        raise NotFoundError("Resident not found")
    pref = await repo.get_meal_preference(session, resident_id)
    return ResidentDetail(
        id=resident.id,
        first_name=resident.first_name,
        last_name=resident.last_name,
        preferred_language=resident.preferred_language,
        service_area=resident.service_area,
        uses_wheelchair=resident.uses_wheelchair,
        is_active=resident.is_active,
        date_of_birth=resident.date_of_birth,
        mobility_notes=resident.mobility_notes,
        meal_preferences=MealPreferenceOut.model_validate(pref) if pref else None,
        family_contacts=[
            FamilyContact(
                user_id=link.user_id,
                full_name=link.user.full_name,
                relationship_label=link.relationship_label,
                is_primary_contact=link.is_primary_contact,
            )
            for link in resident.family_links
        ],
    )


async def get_schedule(
    session: AsyncSession,
    user: User,
    resident_id: uuid.UUID,
    start: date,
    end: date,
    request_id: str | None,
) -> ResidentSchedule:
    if end < start:
        raise AppError("'to' must be on or after 'from'", code="invalid_range")
    if (end - start).days >= MAX_SCHEDULE_DAYS:
        raise AppError(f"Range is limited to {MAX_SCHEDULE_DAYS} days", code="invalid_range")
    await _authorize(session, user, resident_id, "resident.schedule.read", request_id)

    return ResidentSchedule(
        resident_id=resident_id,
        from_date=start,
        to_date=end,
        attendance=[
            AttendanceOut.model_validate(a)
            for a in await repo.attendance_between(session, resident_id, start, end)
        ],
        transport=[
            TransportBookingOut(
                id=b.id,
                service_date=b.service_date,
                direction=b.direction,
                status=b.status,
                departs_at=r.departs_at,
                vehicle_name=v.name,
                pickup_address_label=b.pickup_address_label,
            )
            for b, r, v in await repo.transport_between(session, resident_id, start, end)
        ],
        meals=[
            MealReservationOut(
                id=m.id,
                service_date=m.service_date,
                meal_type=m.meal_type,
                status=m.status,
                meal_name=o.name,
                diet_tags=o.diet_tags,
            )
            for m, o in await repo.meals_between(session, resident_id, start, end)
        ],
        activities=[
            ActivityReservationOut(
                id=r.id,
                activity_id=a.id,
                title=a.title,
                category=a.category,
                starts_at=a.starts_at,
                status=r.status,
            )
            for r, a in await repo.activities_between(session, resident_id, start, end)
        ],
        caregiver_visits=[
            CaregiverVisitOut(
                id=a.id,
                caregiver_name=c.full_name,
                starts_at=a.starts_at,
                ends_at=a.ends_at,
                service_type=a.service_type,
                status=a.status,
            )
            for a, c in await repo.caregiver_visits_between(session, resident_id, start, end)
        ],
    )
