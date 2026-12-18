"""Read-side queries for resident data. Callers must authorize first: these functions do not."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.time import agency_tz
from app.models import (
    Activity,
    ActivityReservation,
    AttendanceRecord,
    Caregiver,
    CaregiverAssignment,
    MealOption,
    MealReservation,
    Resident,
    ResidentFamilyLink,
    ResidentMealPreference,
    TransportBooking,
    TransportRun,
    TransportVehicle,
)


async def list_residents(
    session: AsyncSession,
    allowed_ids: Select[uuid.UUID] | None,
    search: str | None,
    limit: int,
    offset: int,
) -> Sequence[Resident]:
    q = select(Resident).order_by(Resident.last_name, Resident.first_name)
    if allowed_ids is not None:
        q = q.where(Resident.id.in_(allowed_ids))
    if search:
        pattern = f"%{search.strip()}%"
        q = q.where(Resident.first_name.ilike(pattern) | Resident.last_name.ilike(pattern))
    return (await session.scalars(q.limit(limit).offset(offset))).all()


async def get_resident_with_links(session: AsyncSession, resident_id: uuid.UUID) -> Resident | None:
    return await session.scalar(
        select(Resident)
        .where(Resident.id == resident_id)
        .options(selectinload(Resident.family_links).selectinload(ResidentFamilyLink.user))
    )


async def get_meal_preference(
    session: AsyncSession, resident_id: uuid.UUID
) -> ResidentMealPreference | None:
    return await session.scalar(
        select(ResidentMealPreference).where(ResidentMealPreference.resident_id == resident_id)
    )


def _day_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    tz = agency_tz()
    return (
        datetime.combine(start, time.min, tzinfo=tz),
        datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz),
    )


async def attendance_between(
    session: AsyncSession, resident_id: uuid.UUID, start: date, end: date
) -> Sequence[AttendanceRecord]:
    return (
        await session.scalars(
            select(AttendanceRecord)
            .where(
                AttendanceRecord.resident_id == resident_id,
                AttendanceRecord.service_date.between(start, end),
            )
            .order_by(AttendanceRecord.service_date)
        )
    ).all()


async def transport_between(
    session: AsyncSession, resident_id: uuid.UUID, start: date, end: date
) -> Sequence[tuple[TransportBooking, TransportRun, TransportVehicle]]:
    rows = await session.execute(
        select(TransportBooking, TransportRun, TransportVehicle)
        .join(TransportRun, TransportRun.id == TransportBooking.run_id)
        .join(TransportVehicle, TransportVehicle.id == TransportRun.vehicle_id)
        .where(
            TransportBooking.resident_id == resident_id,
            TransportBooking.service_date.between(start, end),
        )
        .order_by(TransportRun.departs_at)
    )
    return [(b, r, v) for b, r, v in rows.all()]


async def meals_between(
    session: AsyncSession, resident_id: uuid.UUID, start: date, end: date
) -> Sequence[tuple[MealReservation, MealOption]]:
    rows = await session.execute(
        select(MealReservation, MealOption)
        .join(MealOption, MealOption.id == MealReservation.meal_option_id)
        .where(
            MealReservation.resident_id == resident_id,
            MealReservation.service_date.between(start, end),
        )
        .order_by(MealReservation.service_date, MealReservation.meal_type)
    )
    return [(m, o) for m, o in rows.all()]


async def activities_between(
    session: AsyncSession, resident_id: uuid.UUID, start: date, end: date
) -> Sequence[tuple[ActivityReservation, Activity]]:
    lo, hi = _day_bounds(start, end)
    rows = await session.execute(
        select(ActivityReservation, Activity)
        .join(Activity, Activity.id == ActivityReservation.activity_id)
        .where(
            ActivityReservation.resident_id == resident_id,
            Activity.starts_at >= lo,
            Activity.starts_at < hi,
        )
        .order_by(Activity.starts_at)
    )
    return [(r, a) for r, a in rows.all()]


async def caregiver_visits_between(
    session: AsyncSession, resident_id: uuid.UUID, start: date, end: date
) -> Sequence[tuple[CaregiverAssignment, Caregiver]]:
    lo, hi = _day_bounds(start, end)
    rows = await session.execute(
        select(CaregiverAssignment, Caregiver)
        .join(Caregiver, Caregiver.id == CaregiverAssignment.caregiver_id)
        .where(
            CaregiverAssignment.resident_id == resident_id,
            CaregiverAssignment.starts_at >= lo,
            CaregiverAssignment.starts_at < hi,
        )
        .order_by(CaregiverAssignment.starts_at)
    )
    return [(a, c) for a, c in rows.all()]
