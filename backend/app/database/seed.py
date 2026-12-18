"""Deterministic, idempotent synthetic seed data.

    python -m app.database.seed

* Every person, place and schedule here is FICTIONAL. Names are invented; there are no real
  addresses, phone numbers or medical records.
* IDs are uuid5(name) so they are stable across runs and machines (handy for demos and tests).
* Inserts use ON CONFLICT DO NOTHING, and derived counters (seats) are recomputed at the end,
  so running the seed twice changes nothing.
* Schedules cover a rolling window around "today" in the agency timezone.
"""

import asyncio
import random
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.time import agency_today, agency_tz
from app.database.session import dispose_engine, get_sessionmaker
from app.models import (
    Activity,
    ActivityCategory,
    ActivityReservation,
    AgentConfig,
    AssignmentStatus,
    AttendanceRecord,
    AttendanceStatus,
    Base,
    BookingStatus,
    BusinessRuleConfig,
    Caregiver,
    CaregiverAssignment,
    CaregiverAvailability,
    Language,
    MealOption,
    MealReservation,
    MealType,
    ReservationStatus,
    Resident,
    ResidentFamilyLink,
    ResidentMealPreference,
    Role,
    TransportBooking,
    TransportDirection,
    TransportRun,
    TransportVehicle,
    User,
)
from app.prompts.registry import seed_prompts
from app.security.passwords import hash_password

NS = uuid.UUID("6f1b6b0e-1c1e-4f4e-9a59-ca4ef10a0001")
EMAIL_DOMAIN = "careflow.example.com"  # RFC 2606 reserved domain: can never reach a real inbox
PAST_DAYS = 7
FUTURE_DAYS = 14
AGENTS = (
    "supervisor",
    "attendance",
    "transportation",
    "meals",
    "caregiver",
    "activities",
    "notification",
    "verifier",
)


def sid(*parts: object) -> uuid.UUID:
    return uuid.uuid5(NS, "/".join(str(p) for p in parts))


def rng_for(*parts: object) -> random.Random:
    """Per-row deterministic randomness: the same row always gets the same 'random' choice, no
    matter which day the seed runs or what else was generated before it."""
    return random.Random(sid("rng", *parts).int)


# --------------------------------------------------------------------------- synthetic catalog


@dataclass(frozen=True)
class StaffSeed:
    key: str
    name: str
    role: Role
    lang: Language = Language.EN


STAFF = [
    StaffSeed("admin", "Asha Admin", Role.ADMIN),
    StaffSeed("coord.meera", "Meera Coordinator", Role.COORDINATOR, Language.GU),
    StaffSeed("coord.daniel", "Daniel Coordinator", Role.COORDINATOR),
    StaffSeed("driver.ravi", "Ravi Driver", Role.TRANSPORT_STAFF, Language.HI),
    StaffSeed("driver.sam", "Sam Driver", Role.TRANSPORT_STAFF),
]


@dataclass(frozen=True)
class ResidentSeed:
    key: str
    first: str
    last: str
    born: date
    lang: Language
    area: str
    wheelchair: bool
    diet: tuple[str, ...]
    allergies: tuple[str, ...]
    weekdays: tuple[int, ...]  # 0 = Monday; days they attend the center


RESIDENTS = [
    ResidentSeed(
        "r01",
        "Harshad",
        "Mehta",
        date(1944, 3, 2),
        Language.GU,
        "Riverside",
        False,
        ("vegetarian",),
        (),
        (0, 1, 2, 3, 4),
    ),
    ResidentSeed(
        "r02",
        "Kokila",
        "Mehta",
        date(1947, 8, 19),
        Language.GU,
        "Riverside",
        False,
        ("vegetarian", "diabetic_friendly"),
        (),
        (0, 1, 2, 3, 4),
    ),
    ResidentSeed(
        "r03",
        "Ramesh",
        "Trivedi",
        date(1940, 1, 11),
        Language.GU,
        "Oak Hill",
        True,
        ("jain",),
        (),
        (0, 2, 4),
    ),
    ResidentSeed(
        "r04",
        "Savita",
        "Joshi",
        date(1942, 6, 23),
        Language.HI,
        "Oak Hill",
        False,
        ("vegetarian",),
        ("peanut",),
        (1, 3),
    ),
    ResidentSeed(
        "r05",
        "Mohan",
        "Verma",
        date(1939, 11, 30),
        Language.HI,
        "Maple Park",
        False,
        ("vegetarian", "diabetic_friendly"),
        (),
        (0, 1, 2, 3, 4),
    ),
    ResidentSeed(
        "r06",
        "Leela",
        "Pandya",
        date(1945, 4, 14),
        Language.GU,
        "Maple Park",
        False,
        ("jain",),
        ("dairy",),
        (0, 2, 4),
    ),
    ResidentSeed(
        "r07",
        "George",
        "Thomas",
        date(1943, 9, 5),
        Language.EN,
        "Lakeview",
        False,
        (),
        ("shellfish",),
        (1, 2, 3),
    ),
    ResidentSeed(
        "r08",
        "Nirmala",
        "Desai",
        date(1941, 12, 1),
        Language.GU,
        "Lakeview",
        True,
        ("vegetarian",),
        (),
        (0, 1, 2, 3, 4),
    ),
    ResidentSeed(
        "r09",
        "Prakash",
        "Shah",
        date(1946, 2, 27),
        Language.GU,
        "Riverside",
        False,
        ("vegetarian",),
        ("tree_nut",),
        (0, 3),
    ),
    ResidentSeed(
        "r10",
        "Usha",
        "Kapoor",
        date(1944, 7, 8),
        Language.HI,
        "Maple Park",
        False,
        ("vegetarian",),
        (),
        (1, 2, 4),
    ),
    ResidentSeed(
        "r11",
        "Dinesh",
        "Patel",
        date(1938, 10, 16),
        Language.GU,
        "Oak Hill",
        False,
        ("vegetarian", "diabetic_friendly"),
        (),
        (0, 1, 2, 3, 4),
    ),
    ResidentSeed(
        "r12", "Margaret", "Lee", date(1945, 5, 21), Language.EN, "Lakeview", False, (), (), (0, 2)
    ),
]

# family user key -> (display name, language,
#   [(resident key, user is resident's ..., resident is user's ..., primary contact)])
FAMILIES: dict[str, tuple[str, Language, list[tuple[str, str, str, bool]]]] = {
    "family.nisha": (
        "Nisha Mehta",
        Language.EN,
        [("r01", "daughter", "father", True), ("r02", "daughter", "mother", True)],
    ),
    "family.kiran": ("Kiran Trivedi", Language.GU, [("r03", "son", "father", True)]),
    "family.anjali": ("Anjali Joshi", Language.HI, [("r04", "daughter", "mother", True)]),
    "family.vikram": ("Vikram Verma", Language.HI, [("r05", "son", "father", True)]),
    "family.hetal": (
        "Hetal Pandya",
        Language.GU,
        [("r06", "daughter-in-law", "mother-in-law", True)],
    ),
    "family.sarah": ("Sarah Thomas", Language.EN, [("r07", "daughter", "father", True)]),
    "family.jay": ("Jay Desai", Language.EN, [("r08", "grandson", "grandmother", True)]),
    "family.rupal": (
        "Rupal Shah",
        Language.GU,
        [("r09", "daughter", "father", True), ("r01", "niece", "uncle", False)],
    ),
}

# caregiver key -> (name, languages, skills, areas, weekday availability windows)
CAREGIVERS: dict[str, tuple[str, list[str], list[str], list[str], list[tuple[int, time, time]]]] = {
    "cg.bhavna": (
        "Bhavna Caregiver",
        ["gu", "hi", "en"],
        ["personal_care", "mobility_assist", "companionship"],
        ["Riverside", "Oak Hill"],
        [(d, time(8), time(14)) for d in range(0, 5)],
    ),
    "cg.farhan": (
        "Farhan Caregiver",
        ["hi", "en"],
        ["personal_care", "meal_prep", "companionship"],
        ["Maple Park", "Lakeview"],
        [(d, time(9), time(17)) for d in range(0, 5)],
    ),
    "cg.grace": (
        "Grace Caregiver",
        ["en"],
        ["dementia_care", "personal_care", "mobility_assist"],
        ["Lakeview", "Riverside"],
        [(d, time(7), time(13)) for d in (0, 1, 2, 3, 4, 5)],
    ),
    "cg.jignesh": (
        "Jignesh Caregiver",
        ["gu", "en"],
        ["mobility_assist", "companionship", "meal_prep"],
        ["Oak Hill", "Maple Park"],
        [(d, time(12), time(20)) for d in range(0, 7)],
    ),
    "cg.pooja": (
        "Pooja Caregiver",
        ["gu", "hi"],
        ["dementia_care", "personal_care", "meal_prep"],
        ["Riverside", "Maple Park"],
        [(d, time(8), time(16)) for d in (0, 2, 4, 5)],
    ),
    "cg.lin": (
        "Lin Caregiver",
        ["en"],
        ["companionship", "meal_prep"],
        ["Lakeview", "Oak Hill"],
        [(d, time(10), time(18)) for d in (1, 3, 5, 6)],
    ),
}

VEHICLES = [
    ("Van A", 10, 2, ["Riverside", "Oak Hill"], "driver.ravi"),
    ("Van B", 8, 1, ["Maple Park", "Lakeview"], "driver.sam"),
]

BREAKFASTS = [
    ("Poha with peanuts", ["vegetarian", "vegan"], ["peanut"]),
    ("Upma (no onion, no garlic)", ["vegetarian", "jain", "vegan"], []),
    ("Masala oats, low sugar", ["vegetarian", "diabetic_friendly"], ["dairy"]),
]
LUNCHES = [
    ("Gujarati thali", ["vegetarian"], ["dairy"]),
    ("Jain thali (no root vegetables)", ["vegetarian", "jain"], ["dairy"]),
    ("Moong dal khichdi, diabetic-friendly", ["vegetarian", "diabetic_friendly", "vegan"], []),
    ("Grilled chicken and rice", [], []),
]

ACTIVITY_TEMPLATES = [
    # (title, category, weekday, start, minutes, capacity, location, requires_transport)
    ("Chair yoga", ActivityCategory.RECREATION, 0, time(10, 30), 45, 15, "Center hall", False),
    ("Bhajan sandhya", ActivityCategory.RELIGIOUS, 1, time(13, 30), 60, 20, "Center hall", False),
    (
        "Garba and folk dance (seated option)",
        ActivityCategory.CULTURAL,
        2,
        time(11, 0),
        60,
        18,
        "Center hall",
        False,
    ),
    (
        "Memory games and carrom",
        ActivityCategory.RECREATION,
        3,
        time(13, 0),
        60,
        12,
        "Activity room",
        False,
    ),
    (
        "Grocery outing",
        ActivityCategory.OUTING,
        4,
        time(10, 0),
        120,
        6,
        "Neighbourhood market",
        True,
    ),
    (
        "Temple outing",
        ActivityCategory.OUTING,
        5,
        time(9, 30),
        180,
        8,
        "Community temple (fictional)",
        True,
    ),
]

BUSINESS_RULES: list[tuple[str, Any, str]] = [
    (
        "change_deadline_hour_local",
        18,
        "Next-day attendance/transport/meal changes are due before this hour (agency time).",
    ),
    ("max_workflow_iterations", 8, "Hard stop for supervisor re-planning loops."),
    ("max_tool_retries", 3, "Bounded retries for failed tool executions."),
    ("retry_backoff_base_seconds", 0.5, "Exponential backoff base for retries."),
    (
        "activity_waitlist_enabled",
        False,
        "Whether over-capacity activity requests join a waitlist.",
    ),
]


# --------------------------------------------------------------------------- helpers


async def _upsert(session: AsyncSession, model: type[Base], rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    result = await session.execute(insert(model).values(rows).on_conflict_do_nothing())
    return int(getattr(result, "rowcount", 0) or 0)


def _at(day: date, t: time) -> datetime:
    return datetime.combine(day, t, tzinfo=agency_tz()).astimezone(UTC)


def _pick_meal(
    options: list[tuple[str, list[str], list[str]]],
    diet: tuple[str, ...],
    allergies: tuple[str, ...],
) -> tuple[str, list[str], list[str]] | None:
    """First option satisfying every documented diet tag and avoiding every allergen."""
    for opt in options:
        _name, tags, allergens = opt
        if set(diet) <= set(tags) and not set(allergies) & set(allergens):
            return opt
    return None


# --------------------------------------------------------------------------- seed


async def seed(session: AsyncSession, today: date | None = None) -> dict[str, int]:
    today = today or agency_today()
    pw = hash_password(get_settings().seed_user_password)
    counts: dict[str, int] = {}
    now = datetime.now(UTC)

    # ---- users
    users: list[dict[str, Any]] = [
        {
            "id": sid("user", s.key),
            "email": f"{s.key}@{EMAIL_DOMAIN}",
            "full_name": s.name,
            "password_hash": pw,
            "role": s.role,
            "preferred_language": s.lang,
            "is_active": True,
        }
        for s in STAFF
    ]
    users += [
        {
            "id": sid("user", k),
            "email": f"{k}@{EMAIL_DOMAIN}",
            "full_name": name,
            "password_hash": pw,
            "role": Role.FAMILY,
            "preferred_language": lang,
            "is_active": True,
        }
        for k, (name, lang, _) in FAMILIES.items()
    ]
    users += [
        {
            "id": sid("user", k),
            "email": f"{k}@{EMAIL_DOMAIN}",
            "full_name": v[0],
            "password_hash": pw,
            "role": Role.CAREGIVER,
            "preferred_language": Language(v[1][0]),
            "is_active": True,
        }
        for k, v in CAREGIVERS.items()
    ]
    # One deactivated account, used to demonstrate/test that inactive users cannot sign in.
    users.append(
        {
            "id": sid("user", "family.former"),
            "email": f"family.former@{EMAIL_DOMAIN}",
            "full_name": "Former Family Member",
            "password_hash": pw,
            "role": Role.FAMILY,
            "preferred_language": Language.EN,
            "is_active": False,
        }
    )
    counts["users"] = await _upsert(session, User, users)

    # ---- residents, links, meal preferences
    counts["residents"] = await _upsert(
        session,
        Resident,
        [
            {
                "id": sid("resident", r.key),
                "first_name": r.first,
                "last_name": r.last,
                "date_of_birth": r.born,
                "preferred_language": r.lang,
                "service_area": r.area,
                "uses_wheelchair": r.wheelchair,
                "is_active": True,
                "mobility_notes": "Uses wheelchair; needs lift-equipped vehicle."
                if r.wheelchair
                else None,
            }
            for r in RESIDENTS
        ],
    )
    counts["family_links"] = await _upsert(
        session,
        ResidentFamilyLink,
        [
            {
                "id": sid("link", fk, rk),
                "resident_id": sid("resident", rk),
                "user_id": sid("user", fk),
                "relationship_label": rel,
                "resident_relationship": resident_rel,
                "is_primary_contact": primary,
                "can_approve_changes": primary,
            }
            for fk, (_, _, links) in FAMILIES.items()
            for rk, rel, resident_rel, primary in links
        ],
    )
    # Backfill rows created before resident_relationship existed (no-op once filled).
    backfilled = 0
    for fk, (_, _, links) in FAMILIES.items():
        for rk, _, resident_rel, _ in links:
            res = await session.execute(
                update(ResidentFamilyLink)
                .where(
                    ResidentFamilyLink.id == sid("link", fk, rk),
                    ResidentFamilyLink.resident_relationship.is_distinct_from(resident_rel),
                )
                .values(resident_relationship=resident_rel)
            )
            backfilled += int(getattr(res, "rowcount", 0) or 0)
    counts["family_link_relationships"] = backfilled
    counts["meal_preferences"] = await _upsert(
        session,
        ResidentMealPreference,
        [
            {
                "id": sid("mealpref", r.key),
                "resident_id": sid("resident", r.key),
                "diet_tags": list(r.diet),
                "allergy_restrictions": list(r.allergies),
                "notes": "Documented by coordinator at intake (synthetic).",
                "documented_by_user_id": sid("user", "coord.meera"),
                "documented_at": now,
            }
            for r in RESIDENTS
        ],
    )

    # ---- caregivers + availability
    counts["caregivers"] = await _upsert(
        session,
        Caregiver,
        [
            {
                "id": sid("caregiver", k),
                "user_id": sid("user", k),
                "full_name": v[0],
                "languages": v[1],
                "skills": v[2],
                "service_areas": v[3],
                "is_active": True,
            }
            for k, v in CAREGIVERS.items()
        ],
    )
    counts["caregiver_availability"] = await _upsert(
        session,
        CaregiverAvailability,
        [
            {
                "id": sid("avail", k, wd),
                "caregiver_id": sid("caregiver", k),
                "weekday": wd,
                "start_time": st,
                "end_time": et,
            }
            for k, v in CAREGIVERS.items()
            for wd, st, et in v[4]
        ],
    )

    # ---- vehicles
    counts["vehicles"] = await _upsert(
        session,
        TransportVehicle,
        [
            {
                "id": sid("vehicle", name),
                "name": name,
                "capacity": cap,
                "wheelchair_capacity": wc,
                "service_areas": areas,
                "is_active": True,
            }
            for name, cap, wc, areas, _ in VEHICLES
        ],
    )

    days = [today + timedelta(days=i) for i in range(-PAST_DAYS, FUTURE_DAYS + 1)]
    center_days = [d for d in days if d.weekday() < 5]

    # ---- activities (+ outing transport runs)
    activities: list[dict[str, Any]] = []
    for d in days:
        for title, cat, wd, st, mins, cap, loc, needs_transport in ACTIVITY_TEMPLATES:
            if d.weekday() == wd:
                start = _at(d, st)
                activities.append(
                    {
                        "id": sid("activity", title, d),
                        "title": title,
                        "category": cat,
                        "description": f"{title} (synthetic demo event).",
                        "starts_at": start,
                        "ends_at": start + timedelta(minutes=mins),
                        "location_label": loc,
                        "capacity": cap,
                        "seats_reserved": 0,
                        "requires_transport": needs_transport,
                    }
                )
    counts["activities"] = await _upsert(session, Activity, activities)

    # ---- runs, meals, attendance, bookings, reservations
    runs: list[dict[str, Any]] = []
    meal_opts: list[dict[str, Any]] = []
    attendance: list[dict[str, Any]] = []
    bookings: list[dict[str, Any]] = []
    meal_res: list[dict[str, Any]] = []
    vehicle_for_area = {a: v for v in VEHICLES for a in v[3]}

    for d in center_days:
        for name, _, _, _, driver in VEHICLES:
            for direction, t in (
                (TransportDirection.PICKUP, time(8, 0)),
                (TransportDirection.DROPOFF, time(15, 30)),
            ):
                runs.append(
                    {
                        "id": sid("run", name, d, direction),
                        "vehicle_id": sid("vehicle", name),
                        "service_date": d,
                        "direction": direction,
                        "departs_at": _at(d, t),
                        "driver_user_id": sid("user", driver),
                        "seats_booked": 0,
                    }
                )
        for meal_type, options in ((MealType.BREAKFAST, BREAKFASTS), (MealType.LUNCH, LUNCHES)):
            for mname, tags, allergens in options:
                meal_opts.append(
                    {
                        "id": sid("meal", d, meal_type, mname),
                        "service_date": d,
                        "meal_type": meal_type,
                        "name": mname,
                        "diet_tags": tags,
                        "allergens": allergens,
                    }
                )

        for r in RESIDENTS:
            if d.weekday() not in r.weekdays:
                continue
            if d < today:
                absent = rng_for("absent", r.key, d).random() < 0.1
                status = AttendanceStatus.ABSENT if absent else AttendanceStatus.ATTENDED
            else:
                status = AttendanceStatus.SCHEDULED
            attendance.append(
                {
                    "id": sid("attendance", r.key, d),
                    "resident_id": sid("resident", r.key),
                    "service_date": d,
                    "status": status,
                    "reason": "Unwell (synthetic)" if status is AttendanceStatus.ABSENT else None,
                }
            )
            vname = vehicle_for_area[r.area][0]
            for direction in (TransportDirection.PICKUP, TransportDirection.DROPOFF):
                bookings.append(
                    {
                        "id": sid("booking", r.key, d, direction),
                        "run_id": sid("run", vname, d, direction),
                        "resident_id": sid("resident", r.key),
                        "service_date": d,
                        "direction": direction,
                        "status": BookingStatus.BOOKED,
                        "pickup_address_label": f"Home ({r.area}, synthetic)",
                    }
                )
            for meal_type, options in ((MealType.BREAKFAST, BREAKFASTS), (MealType.LUNCH, LUNCHES)):
                choice = _pick_meal(options, r.diet, r.allergies)
                if choice:
                    meal_res.append(
                        {
                            "id": sid("mealres", r.key, d, meal_type),
                            "resident_id": sid("resident", r.key),
                            "meal_option_id": sid("meal", d, meal_type, choice[0]),
                            "service_date": d,
                            "meal_type": meal_type,
                            "status": ReservationStatus.RESERVED,
                        }
                    )

    counts["transport_runs"] = await _upsert(session, TransportRun, runs)
    counts["meal_options"] = await _upsert(session, MealOption, meal_opts)
    counts["attendance"] = await _upsert(session, AttendanceRecord, attendance)
    counts["transport_bookings"] = await _upsert(session, TransportBooking, bookings)
    counts["meal_reservations"] = await _upsert(session, MealReservation, meal_res)

    # Activity reservations: a few residents per event; the Grocery outing is left nearly full
    # (5 of 6) so the capacity rule can be demonstrated.
    act_res: list[dict[str, Any]] = []
    for a in activities:
        pool = [
            r for r in RESIDENTS if a["starts_at"].astimezone(agency_tz()).weekday() in r.weekdays
        ]
        pool = pool or RESIDENTS
        rng = rng_for("activity", a["id"])
        n = min(a["capacity"] - 1, 5 if a["title"] == "Grocery outing" else rng.randint(2, 5))
        for r in rng.sample(pool, min(n, len(pool))):
            act_res.append(
                {
                    "id": sid("actres", a["id"], r.key),
                    "activity_id": a["id"],
                    "resident_id": sid("resident", r.key),
                    "status": ReservationStatus.RESERVED,
                }
            )
    counts["activity_reservations"] = await _upsert(session, ActivityReservation, act_res)

    # Caregiver home visits: non-overlapping by construction (one fixed slot per caregiver/day).
    visits: list[dict[str, Any]] = []
    plan = [
        ("cg.bhavna", "r03", time(8, 0)),
        ("cg.farhan", "r07", time(16, 0)),
        ("cg.grace", "r08", time(7, 0)),
        ("cg.jignesh", "r11", time(17, 0)),
        ("cg.pooja", "r06", time(15, 0)),
    ]
    for d in days:
        for cg, rk, st in plan:
            avail = CAREGIVERS[cg][4]
            if any(
                wd == d.weekday()
                and s <= st
                and (datetime.combine(d, st) + timedelta(hours=2)).time() <= e
                for wd, s, e in avail
            ):
                start = _at(d, st)
                visits.append(
                    {
                        "id": sid("visit", cg, rk, d),
                        "caregiver_id": sid("caregiver", cg),
                        "resident_id": sid("resident", rk),
                        "starts_at": start,
                        "ends_at": start + timedelta(hours=2),
                        "service_type": "home_visit",
                        "status": AssignmentStatus.COMPLETED
                        if d < today
                        else AssignmentStatus.SCHEDULED,
                    }
                )
    counts["caregiver_assignments"] = await _upsert(session, CaregiverAssignment, visits)

    # ---- configuration
    counts["business_rules"] = await _upsert(
        session,
        BusinessRuleConfig,
        [
            {
                "id": sid("rule", k),
                "key": k,
                "value": v,
                "description": desc,
                "is_illustrative": True,
            }
            for k, v, desc in BUSINESS_RULES
        ],
    )
    counts["agent_configs"] = await _upsert(
        session,
        AgentConfig,
        [
            {
                "id": sid("agentcfg", a),
                "agent": a,
                # "default" = follow LLM_PROVIDER and that provider's default model.
                "provider": "default",
                "model": "default",
                "temperature": 0,
                "max_tokens": 2048,
                "enabled": True,
            }
            for a in AGENTS
        ],
    )
    counts["prompt_versions"] = await seed_prompts(session)

    # ---- derived counters: recompute from source rows (idempotent, self-healing)
    booked = (
        select(func.count())
        .select_from(TransportBooking)
        .where(
            TransportBooking.run_id == TransportRun.id,
            TransportBooking.status == BookingStatus.BOOKED,
        )
        .scalar_subquery()
    )
    await session.execute(update(TransportRun).values(seats_booked=booked))
    reserved = (
        select(func.count())
        .select_from(ActivityReservation)
        .where(
            ActivityReservation.activity_id == Activity.id,
            ActivityReservation.status == ReservationStatus.RESERVED,
        )
        .scalar_subquery()
    )
    await session.execute(update(Activity).values(seats_reserved=reserved))

    await session.commit()
    return counts


async def _main() -> None:
    async with get_sessionmaker()() as session:
        counts = await seed(session)
    await dispose_engine()
    inserted = sum(counts.values())
    print(f"Seed complete: {inserted} new rows" + ("" if inserted else " (already seeded)"))
    for k, v in counts.items():
        print(f"  {k:<24}{v}")
    print(
        f"\nDemo password for every seeded account: SEED_USER_PASSWORD (see .env). "
        f"Example logins: admin@{EMAIL_DOMAIN}, family.nisha@{EMAIL_DOMAIN}"
    )


if __name__ == "__main__":
    asyncio.run(_main())
