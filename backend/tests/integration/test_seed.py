import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.seed import seed
from app.models import Activity, TransportBooking, TransportRun, TransportVehicle

pytestmark = pytest.mark.integration


async def test_seed_is_idempotent(session: AsyncSession) -> None:
    counts = await seed(session)
    assert counts and all(v == 0 for v in counts.values()), counts


async def test_seat_counters_match_bookings_and_capacity(session: AsyncSession) -> None:
    rows = await session.execute(
        select(
            TransportRun.seats_booked, func.count(TransportBooking.id), TransportVehicle.capacity
        )
        .join(TransportVehicle, TransportVehicle.id == TransportRun.vehicle_id)
        .outerjoin(TransportBooking, TransportBooking.run_id == TransportRun.id)
        .group_by(TransportRun.id, TransportVehicle.capacity)
    )
    for seats, bookings, capacity in rows:
        assert seats == bookings <= capacity

    acts = (await session.scalars(select(Activity))).all()
    assert all(a.seats_reserved <= a.capacity for a in acts)
    # One activity type is deliberately left one seat from full, for capacity demos.
    assert any(a.title == "Grocery outing" and a.seats_reserved == a.capacity - 1 for a in acts)
