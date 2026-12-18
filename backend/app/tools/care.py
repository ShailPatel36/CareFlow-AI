"""Read and prepare tools for the attendance, transportation and meal agents (FR-06).

`get_*` tools return real rows from the synthetic database. `prepare_*` tools validate a change
against the current rows and return `ProposedAction`s; they never write (the registry rolls their
session back). Agents can't invent ids: actions are built from rows found here.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import agency_today, agency_tz
from app.models import (
    AttendanceRecord,
    AttendanceStatus,
    BookingStatus,
    MealOption,
    MealReservation,
    ReservationStatus,
    Resident,
    ResidentMealPreference,
    TransportBooking,
    TransportRun,
    TransportVehicle,
)
from app.schemas.agents import ActionKind, ProposedAction, ToolResult
from app.tools.base import Tool, ToolContext

MAX_LOOKUP_DAYS = 14


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResidentArgs(_Args):
    resident_id: uuid.UUID


class ResidentDayArgs(_Args):
    resident_id: uuid.UUID
    service_date: date


class AttendanceRangeArgs(_Args):
    resident_id: uuid.UUID
    from_date: date
    to_date: date

    @model_validator(mode="after")
    def _range(self) -> "AttendanceRangeArgs":
        if self.to_date < self.from_date:
            raise ValueError("to_date must be on or after from_date")
        if (self.to_date - self.from_date).days >= MAX_LOOKUP_DAYS:
            raise ValueError(f"range is limited to {MAX_LOOKUP_DAYS} days")
        return self


class AttendanceUpdateArgs(ResidentDayArgs):
    reason: str = Field(default="Family reported absence", max_length=200)


class RideCancellationArgs(ResidentDayArgs):
    directions: list[Literal["pickup", "dropoff"]] = Field(
        default_factory=list, description="Empty means every ride that day"
    )


class MealUpdateArgs(ResidentDayArgs):
    meal_types: list[Literal["breakfast", "lunch"]] = Field(
        default_factory=list, description="Empty means every meal that day"
    )
    action: Literal["cancel"] = "cancel"


class RunArgs(_Args):
    run_id: uuid.UUID


def _local_time(dt: datetime) -> str:
    return dt.astimezone(agency_tz()).strftime("%I:%M %p").lstrip("0")


def _past(d: date) -> ToolResult | None:
    if d < agency_today():
        return ToolResult(ok=False, error="service_date is in the past")
    return None


def _action(
    ctx: ToolContext,
    kind: ActionKind,
    resident_id: uuid.UUID,
    target_id: uuid.UUID,
    service_date: date,
    before: dict[str, object],
    after: dict[str, object],
    details: dict[str, object] | None = None,
) -> ProposedAction:
    return ProposedAction(
        action_id=f"{ctx.task_key}:{kind.value}:{target_id}",
        task_id=ctx.task_key or "",
        agent=ctx.agent,
        kind=kind,
        resident_id=resident_id,
        target_id=target_id,
        service_date=service_date,
        before=before,
        after=after,
        details=details or {},
    )


# --------------------------------------------------------------------------- resident


async def get_resident_profile(s: AsyncSession, a: ResidentArgs, ctx: ToolContext) -> ToolResult:
    r = await s.get(Resident, a.resident_id)
    if r is None:
        return ToolResult(ok=False, error="resident not found")
    return ToolResult(
        ok=True,
        data={
            "resident_id": str(r.id),
            "name": r.full_name,
            "preferred_language": r.preferred_language.value,
            "service_area": r.service_area,
            "uses_wheelchair": r.uses_wheelchair,
        },
    )


# --------------------------------------------------------------------------- attendance


async def get_attendance_schedule(
    s: AsyncSession, a: AttendanceRangeArgs, ctx: ToolContext
) -> ToolResult:
    rows = (
        await s.scalars(
            select(AttendanceRecord)
            .where(
                AttendanceRecord.resident_id == a.resident_id,
                AttendanceRecord.service_date.between(a.from_date, a.to_date),
            )
            .order_by(AttendanceRecord.service_date)
        )
    ).all()
    return ToolResult(
        ok=True,
        data={
            "records": [
                {
                    "id": str(r.id),
                    "service_date": r.service_date.isoformat(),
                    "status": r.status.value,
                    "reason": r.reason,
                }
                for r in rows
            ]
        },
    )


async def prepare_attendance_update(
    s: AsyncSession, a: AttendanceUpdateArgs, ctx: ToolContext
) -> ToolResult:
    if err := _past(a.service_date):
        return err
    rec = await s.scalar(
        select(AttendanceRecord).where(
            AttendanceRecord.resident_id == a.resident_id,
            AttendanceRecord.service_date == a.service_date,
        )
    )
    if rec is None:
        return ToolResult(ok=True, data={"scheduled": False, "note": "not scheduled that day"})
    if rec.status is not AttendanceStatus.SCHEDULED:
        return ToolResult(
            ok=True,
            data={
                "scheduled": True,
                "current_status": rec.status.value,
                "note": "no change needed",
            },
        )
    return ToolResult(
        ok=True,
        data={"scheduled": True, "current_status": rec.status.value},
        proposed_actions=[
            _action(
                ctx,
                ActionKind.ATTENDANCE_MARK_ABSENT,
                a.resident_id,
                rec.id,
                a.service_date,
                {"status": rec.status.value},
                {"status": AttendanceStatus.ABSENT.value, "reason": a.reason},
            )
        ],
    )


# --------------------------------------------------------------------------- transportation


async def _bookings(
    s: AsyncSession, resident_id: uuid.UUID, d: date
) -> list[tuple[TransportBooking, TransportRun, TransportVehicle]]:
    rows = await s.execute(
        select(TransportBooking, TransportRun, TransportVehicle)
        .join(TransportRun, TransportRun.id == TransportBooking.run_id)
        .join(TransportVehicle, TransportVehicle.id == TransportRun.vehicle_id)
        .where(TransportBooking.resident_id == resident_id, TransportBooking.service_date == d)
        .order_by(TransportRun.departs_at)
    )
    return [(b, r, v) for b, r, v in rows.all()]


async def get_transportation_schedule(
    s: AsyncSession, a: ResidentDayArgs, ctx: ToolContext
) -> ToolResult:
    return ToolResult(
        ok=True,
        data={
            "bookings": [
                {
                    "id": str(b.id),
                    "run_id": str(r.id),
                    "direction": b.direction.value,
                    "status": b.status.value,
                    "vehicle": v.name,
                    "departs_at_local": _local_time(r.departs_at),
                }
                for b, r, v in await _bookings(s, a.resident_id, a.service_date)
            ]
        },
    )


async def check_vehicle_capacity(s: AsyncSession, a: RunArgs, ctx: ToolContext) -> ToolResult:
    row = (
        await s.execute(
            select(TransportRun, TransportVehicle)
            .join(TransportVehicle, TransportVehicle.id == TransportRun.vehicle_id)
            .where(TransportRun.id == a.run_id)
        )
    ).first()
    if row is None:
        return ToolResult(ok=False, error="run not found")
    run, v = row
    return ToolResult(
        ok=True,
        data={
            "run_id": str(run.id),
            "vehicle": v.name,
            "capacity": v.capacity,
            "seats_booked": run.seats_booked,
            "seats_available": max(v.capacity - run.seats_booked, 0),
        },
    )


async def prepare_ride_cancellation(
    s: AsyncSession, a: RideCancellationArgs, ctx: ToolContext
) -> ToolResult:
    if err := _past(a.service_date):
        return err
    wanted: set[str] = set(a.directions) or {"pickup", "dropoff", "outing"}
    actions = [
        _action(
            ctx,
            ActionKind.TRANSPORT_CANCEL_BOOKING,
            a.resident_id,
            b.id,
            a.service_date,
            {"status": b.status.value},
            {"status": BookingStatus.CANCELLED.value},
            {"direction": b.direction.value, "vehicle": v.name, "time": _local_time(r.departs_at)},
        )
        for b, r, v in await _bookings(s, a.resident_id, a.service_date)
        if b.status is BookingStatus.BOOKED and b.direction.value in wanted
    ]
    return ToolResult(ok=True, data={"cancellable": len(actions)}, proposed_actions=actions)


# --------------------------------------------------------------------------- meals


async def get_meal_preferences(s: AsyncSession, a: ResidentArgs, ctx: ToolContext) -> ToolResult:
    pref = await s.scalar(
        select(ResidentMealPreference).where(ResidentMealPreference.resident_id == a.resident_id)
    )
    return ToolResult(
        ok=True,
        data={
            "diet_tags": pref.diet_tags if pref else [],
            "allergy_restrictions": pref.allergy_restrictions if pref else [],
            "documented": pref is not None,
        },
    )


async def _reservations(
    s: AsyncSession, resident_id: uuid.UUID, d: date
) -> list[tuple[MealReservation, MealOption]]:
    rows = await s.execute(
        select(MealReservation, MealOption)
        .join(MealOption, MealOption.id == MealReservation.meal_option_id)
        .where(MealReservation.resident_id == resident_id, MealReservation.service_date == d)
        .order_by(MealReservation.meal_type)
    )
    return [(m, o) for m, o in rows.all()]


async def get_meal_reservations(
    s: AsyncSession, a: ResidentDayArgs, ctx: ToolContext
) -> ToolResult:
    return ToolResult(
        ok=True,
        data={
            "reservations": [
                {
                    "id": str(m.id),
                    "meal_type": m.meal_type.value,
                    "status": m.status.value,
                    "meal_name": o.name,
                }
                for m, o in await _reservations(s, a.resident_id, a.service_date)
            ]
        },
    )


async def prepare_meal_update(s: AsyncSession, a: MealUpdateArgs, ctx: ToolContext) -> ToolResult:
    if err := _past(a.service_date):
        return err
    wanted = set(a.meal_types) or {"breakfast", "lunch"}
    actions = [
        _action(
            ctx,
            ActionKind.MEAL_CANCEL_RESERVATION,
            a.resident_id,
            m.id,
            a.service_date,
            {"status": m.status.value},
            {"status": ReservationStatus.CANCELLED.value},
            {"meal_type": m.meal_type.value, "meal_name": o.name},
        )
        for m, o in await _reservations(s, a.resident_id, a.service_date)
        if m.status is ReservationStatus.RESERVED and m.meal_type.value in wanted
    ]
    return ToolResult(ok=True, data={"cancellable": len(actions)}, proposed_actions=actions)


# --------------------------------------------------------------------------- catalogue

TOOLS: list[Tool] = [
    Tool(
        "get_resident_profile",
        "Basic profile of a resident the user may access.",
        ResidentArgs,
        get_resident_profile,
    ),
    Tool(
        "get_attendance_schedule",
        "Day care attendance records for a resident between two dates "
        f"(max {MAX_LOOKUP_DAYS} days).",
        AttendanceRangeArgs,
        get_attendance_schedule,
    ),
    Tool(
        "prepare_attendance_update",
        "Prepare (not apply) marking a resident absent on a date. Returns the proposed change.",
        AttendanceUpdateArgs,
        prepare_attendance_update,
    ),
    Tool(
        "get_transportation_schedule",
        "A resident's ride bookings on a date.",
        ResidentDayArgs,
        get_transportation_schedule,
    ),
    Tool(
        "check_vehicle_capacity",
        "Seats booked and available on one transport run.",
        RunArgs,
        check_vehicle_capacity,
        resident_scoped=False,
    ),
    Tool(
        "prepare_ride_cancellation",
        "Prepare (not apply) cancelling a resident's rides on a date. Returns proposed changes.",
        RideCancellationArgs,
        prepare_ride_cancellation,
    ),
    Tool(
        "get_meal_preferences",
        "A resident's documented diet tags and allergy restrictions.",
        ResidentArgs,
        get_meal_preferences,
    ),
    Tool(
        "get_meal_reservations",
        "A resident's meal reservations on a date.",
        ResidentDayArgs,
        get_meal_reservations,
    ),
    Tool(
        "prepare_meal_update",
        "Prepare (not apply) cancelling a resident's meals on a date. Returns proposed changes.",
        MealUpdateArgs,
        prepare_meal_update,
    ),
]

# Explicit per-agent allow-lists (FR-06). An agent sees and can call only these tools.
AGENT_TOOLS: dict[str, frozenset[str]] = {
    "supervisor": frozenset({"get_resident_profile"}),
    "attendance": frozenset({"get_attendance_schedule", "prepare_attendance_update"}),
    "transportation": frozenset(
        {"get_transportation_schedule", "check_vehicle_capacity", "prepare_ride_cancellation"}
    ),
    "meals": frozenset({"get_meal_preferences", "get_meal_reservations", "prepare_meal_update"}),
}
