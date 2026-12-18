"""The database itself rejects duplicates, over-capacity and overlaps: the last line of defence
behind the (Phase 3) rules engine and executor."""

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Activity,
    AssignmentStatus,
    AttendanceRecord,
    BookingStatus,
    CaregiverAssignment,
    TransportBooking,
    User,
)
from tests.conftest import sid

pytestmark = pytest.mark.integration


async def _expect_integrity_error(session: AsyncSession, obj: object) -> None:
    session.add(obj)
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.flush()
    session.expunge_all()


async def test_duplicate_attendance_rejected(session: AsyncSession) -> None:
    existing = await session.scalar(select(AttendanceRecord).limit(1))
    assert existing is not None
    await _expect_integrity_error(
        session,
        AttendanceRecord(resident_id=existing.resident_id, service_date=existing.service_date),
    )


async def test_second_active_ride_booking_rejected(session: AsyncSession) -> None:
    b = await session.scalar(
        select(TransportBooking).where(TransportBooking.status == BookingStatus.BOOKED).limit(1)
    )
    assert b is not None
    await _expect_integrity_error(
        session,
        TransportBooking(
            run_id=b.run_id,
            resident_id=b.resident_id,
            service_date=b.service_date,
            direction=b.direction,
            pickup_address_label="duplicate",
        ),
    )


async def test_rebooking_after_cancellation_allowed(session: AsyncSession) -> None:
    """The unique index is partial (status='booked'), so a cancelled ride can be re-booked."""
    b = await session.scalar(
        select(TransportBooking).where(TransportBooking.status == BookingStatus.BOOKED).limit(1)
    )
    assert b is not None
    b.status = BookingStatus.CANCELLED
    await session.flush()
    session.add(
        TransportBooking(
            run_id=b.run_id,
            resident_id=b.resident_id,
            service_date=b.service_date,
            direction=b.direction,
            pickup_address_label="rebooked",
        )
    )
    await session.flush()


async def test_activity_over_capacity_rejected(session: AsyncSession) -> None:
    a = await session.scalar(select(Activity).limit(1))
    assert a is not None
    a.seats_reserved = a.capacity + 1
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.flush()


async def test_overlapping_caregiver_assignment_rejected(session: AsyncSession) -> None:
    v = await session.scalar(
        select(CaregiverAssignment)
        .where(CaregiverAssignment.status == AssignmentStatus.SCHEDULED)
        .limit(1)
    )
    assert v is not None
    await _expect_integrity_error(
        session,
        CaregiverAssignment(
            caregiver_id=v.caregiver_id,
            resident_id=sid("resident", "r01"),
            starts_at=v.starts_at + timedelta(minutes=30),
            ends_at=v.ends_at + timedelta(minutes=30),
            service_type="home_visit",
        ),
    )


async def test_back_to_back_caregiver_assignment_allowed(session: AsyncSession) -> None:
    """Ranges are half-open [start, end): a visit may start exactly when the previous one ends."""
    v = await session.scalar(
        select(CaregiverAssignment)
        .where(CaregiverAssignment.status == AssignmentStatus.SCHEDULED)
        .limit(1)
    )
    assert v is not None
    session.add(
        CaregiverAssignment(
            caregiver_id=v.caregiver_id,
            resident_id=sid("resident", "r01"),
            starts_at=v.ends_at,
            ends_at=v.ends_at + timedelta(hours=1),
            service_type="home_visit",
        )
    )
    await session.flush()


async def test_email_unique_case_insensitive(session: AsyncSession) -> None:
    admin = await session.get(User, sid("user", "admin"))
    assert admin is not None
    await _expect_integrity_error(
        session,
        User(
            email=admin.email.upper(),
            full_name="Dup",
            password_hash="x",
            role=admin.role,
            preferred_language=admin.preferred_language,
        ),
    )
