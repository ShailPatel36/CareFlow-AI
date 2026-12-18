"""Care-operations tables. Constraints here are the last line of defence for the business rules
(duplicates, capacity, overlap): even a buggy executor cannot double-book."""

import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPk, pg_enum
from app.models.enums import (
    ActivityCategory,
    AssignmentStatus,
    AttendanceStatus,
    BookingStatus,
    MealType,
    ReservationStatus,
    TransportDirection,
)
from app.models.identity import Caregiver, Resident


def _workflow_fk() -> Mapped[uuid.UUID | None]:
    """Which workflow (if any) last changed this row: links domain records to their audit trail."""
    return mapped_column(ForeignKey("workflows.id", ondelete="SET NULL"), index=True)


class CaregiverAvailability(UUIDPk, Timestamps, Base):
    __tablename__ = "caregiver_availability"
    __table_args__ = (
        CheckConstraint("start_time < end_time", name="start_before_end"),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
    )

    caregiver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("caregivers.id", ondelete="CASCADE"), index=True
    )
    weekday: Mapped[int] = mapped_column(SmallInteger)  # 0 = Monday
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)


class CaregiverAssignment(UUIDPk, Timestamps, Base):
    __tablename__ = "caregiver_assignments"
    __table_args__ = (
        CheckConstraint("starts_at < ends_at", name="start_before_end"),
        # No caregiver can have two overlapping *scheduled* visits (needs btree_gist).
        ExcludeConstraint(
            (Column("caregiver_id"), "="),
            (text("tstzrange(starts_at, ends_at, '[)')"), "&&"),
            name="ex_caregiver_assignments_no_overlap",
            using="gist",
            where=text("status = 'scheduled'"),
        ),
    )

    caregiver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("caregivers.id", ondelete="RESTRICT"), index=True
    )
    resident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("residents.id", ondelete="CASCADE"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    service_type: Mapped[str] = mapped_column(String(50))
    status: Mapped[AssignmentStatus] = mapped_column(
        pg_enum(AssignmentStatus, "assignment_status"), default=AssignmentStatus.SCHEDULED
    )
    workflow_id: Mapped[uuid.UUID | None] = _workflow_fk()

    caregiver: Mapped[Caregiver] = relationship()
    resident: Mapped[Resident] = relationship()


class AttendanceRecord(UUIDPk, Timestamps, Base):
    __tablename__ = "attendance_records"
    __table_args__ = (UniqueConstraint("resident_id", "service_date"),)

    resident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("residents.id", ondelete="CASCADE"), index=True
    )
    service_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[AttendanceStatus] = mapped_column(
        pg_enum(AttendanceStatus, "attendance_status"), default=AttendanceStatus.SCHEDULED
    )
    reason: Mapped[str | None] = mapped_column(String(500))
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    workflow_id: Mapped[uuid.UUID | None] = _workflow_fk()


class TransportVehicle(UUIDPk, Timestamps, Base):
    __tablename__ = "transport_vehicles"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("wheelchair_capacity >= 0", name="wheelchair_capacity_nonneg"),
    )

    name: Mapped[str] = mapped_column(String(100), unique=True)
    capacity: Mapped[int] = mapped_column(Integer)
    wheelchair_capacity: Mapped[int] = mapped_column(Integer, default=0)
    service_areas: Mapped[list[str]] = mapped_column(ARRAY(String(100)))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class TransportRun(UUIDPk, Timestamps, Base):
    """One scheduled trip of one vehicle (e.g. Van A, 2026-12-18, pickup, 08:00)."""

    __tablename__ = "transport_runs"
    __table_args__ = (
        UniqueConstraint("vehicle_id", "service_date", "direction", "departs_at"),
        CheckConstraint("seats_booked >= 0", name="seats_nonneg"),
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transport_vehicles.id", ondelete="RESTRICT"), index=True
    )
    service_date: Mapped[date] = mapped_column(Date, index=True)
    direction: Mapped[TransportDirection] = mapped_column(
        pg_enum(TransportDirection, "transport_direction")
    )
    departs_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    driver_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    activity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("activities.id", ondelete="SET NULL")
    )
    seats_booked: Mapped[int] = mapped_column(Integer, default=0)

    vehicle: Mapped[TransportVehicle] = relationship()


class TransportBooking(UUIDPk, Timestamps, Base):
    __tablename__ = "transport_bookings"
    __table_args__ = (
        # At most one *active* booking per resident, day and direction.
        Index(
            "uq_transport_bookings_active",
            "resident_id",
            "service_date",
            "direction",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transport_runs.id", ondelete="RESTRICT"), index=True
    )
    resident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("residents.id", ondelete="CASCADE"), index=True
    )
    service_date: Mapped[date] = mapped_column(Date)
    direction: Mapped[TransportDirection] = mapped_column(
        pg_enum(TransportDirection, "transport_direction")
    )
    status: Mapped[BookingStatus] = mapped_column(
        pg_enum(BookingStatus, "booking_status"), default=BookingStatus.BOOKED
    )
    pickup_address_label: Mapped[str] = mapped_column(String(200))
    workflow_id: Mapped[uuid.UUID | None] = _workflow_fk()

    run: Mapped[TransportRun] = relationship()


class MealOption(UUIDPk, Timestamps, Base):
    __tablename__ = "meal_options"
    __table_args__ = (UniqueConstraint("service_date", "meal_type", "name"),)

    service_date: Mapped[date] = mapped_column(Date, index=True)
    meal_type: Mapped[MealType] = mapped_column(pg_enum(MealType, "meal_type"))
    name: Mapped[str] = mapped_column(String(150))
    diet_tags: Mapped[list[str]] = mapped_column(ARRAY(String(50)))
    allergens: Mapped[list[str]] = mapped_column(ARRAY(String(50)))


class ResidentMealPreference(UUIDPk, Timestamps, Base):
    """Documented (not inferred) dietary needs. Only staff can change this table."""

    __tablename__ = "resident_meal_preferences"

    resident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("residents.id", ondelete="CASCADE"), unique=True
    )
    diet_tags: Mapped[list[str]] = mapped_column(ARRAY(String(50)))
    allergy_restrictions: Mapped[list[str]] = mapped_column(ARRAY(String(50)))
    notes: Mapped[str | None] = mapped_column(String(500))
    documented_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    documented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MealReservation(UUIDPk, Timestamps, Base):
    __tablename__ = "meal_reservations"
    __table_args__ = (
        Index(
            "uq_meal_reservations_active",
            "resident_id",
            "service_date",
            "meal_type",
            unique=True,
            postgresql_where=text("status = 'reserved'"),
        ),
    )

    resident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("residents.id", ondelete="CASCADE"), index=True
    )
    meal_option_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("meal_options.id", ondelete="RESTRICT")
    )
    service_date: Mapped[date] = mapped_column(Date)
    meal_type: Mapped[MealType] = mapped_column(pg_enum(MealType, "meal_type"))
    status: Mapped[ReservationStatus] = mapped_column(
        pg_enum(ReservationStatus, "reservation_status"), default=ReservationStatus.RESERVED
    )
    workflow_id: Mapped[uuid.UUID | None] = _workflow_fk()

    meal_option: Mapped[MealOption] = relationship()


class Activity(UUIDPk, Timestamps, Base):
    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("seats_reserved >= 0", name="seats_nonneg"),
        CheckConstraint("seats_reserved <= capacity", name="within_capacity"),
        CheckConstraint("starts_at < ends_at", name="start_before_end"),
    )

    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[ActivityCategory] = mapped_column(
        pg_enum(ActivityCategory, "activity_category")
    )
    description: Mapped[str | None] = mapped_column(String(1000))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location_label: Mapped[str] = mapped_column(String(200))
    capacity: Mapped[int] = mapped_column(Integer)
    seats_reserved: Mapped[int] = mapped_column(Integer, default=0)
    requires_transport: Mapped[bool] = mapped_column(Boolean, default=False)


class ActivityReservation(UUIDPk, Timestamps, Base):
    __tablename__ = "activity_reservations"
    __table_args__ = (
        Index(
            "uq_activity_reservations_active",
            "activity_id",
            "resident_id",
            unique=True,
            postgresql_where=text("status = 'reserved'"),
        ),
    )

    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE"), index=True
    )
    resident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("residents.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[ReservationStatus] = mapped_column(
        pg_enum(ReservationStatus, "reservation_status"), default=ReservationStatus.RESERVED
    )
    workflow_id: Mapped[uuid.UUID | None] = _workflow_fk()

    activity: Mapped[Activity] = relationship()
