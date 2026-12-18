"""Role-based access to resident data (FR-01): family members see only linked residents."""

from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import agency_today
from app.models import AuditDecision, AuditLog
from tests.conftest import login, sid

pytestmark = pytest.mark.integration

R = {k: str(sid("resident", k)) for k in [f"r{i:02d}" for i in range(1, 13)]}


async def _ids(client: AsyncClient, headers: dict[str, str]) -> set[str]:
    r = await client.get("/api/v1/residents", headers=headers)
    assert r.status_code == 200, r.text
    return {row["id"] for row in r.json()}


@pytest.mark.parametrize("who", ["admin", "coord.meera"])
async def test_staff_wide_roles_see_all_residents(client: AsyncClient, who: str) -> None:
    assert await _ids(client, await login(client, who)) == set(R.values())


async def test_family_sees_only_linked_residents(client: AsyncClient) -> None:
    assert await _ids(client, await login(client, "family.nisha")) == {R["r01"], R["r02"]}
    assert await _ids(client, await login(client, "family.kiran")) == {R["r03"]}


async def test_caregiver_sees_only_assigned_residents(client: AsyncClient) -> None:
    assert await _ids(client, await login(client, "cg.bhavna")) == {R["r03"]}
    # A caregiver with no visits sees nobody.
    assert await _ids(client, await login(client, "cg.lin")) == set()


async def test_transport_staff_sees_only_riders_on_their_runs(client: AsyncClient) -> None:
    # Van A (driver.ravi) serves Riverside + Oak Hill.
    expected = {R[k] for k in ("r01", "r02", "r03", "r04", "r09", "r11")}
    assert await _ids(client, await login(client, "driver.ravi")) == expected


async def test_family_can_read_linked_resident_detail(client: AsyncClient) -> None:
    headers = await login(client, "family.nisha")
    r = await client.get(f"/api/v1/residents/{R['r02']}", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["first_name"] == "Kokila"
    assert body["meal_preferences"]["diet_tags"] == ["vegetarian", "diabetic_friendly"]
    assert any(c["full_name"] == "Nisha Mehta" for c in body["family_contacts"])


async def test_family_cannot_read_unlinked_resident_and_denial_is_audited(
    client: AsyncClient, session: AsyncSession
) -> None:
    headers = await login(client, "family.nisha")
    for path in (f"/api/v1/residents/{R['r07']}", f"/api/v1/residents/{R['r07']}/schedule"):
        r = await client.get(path, headers=headers)
        assert r.status_code == 404, path
        assert r.json()["error"]["code"] == "not_found"

    denials = (
        await session.scalars(
            select(AuditLog).where(
                AuditLog.actor_user_id == sid("user", "family.nisha"),
                AuditLog.entity_id == R["r07"],
                AuditLog.decision == AuditDecision.DENIED,
            )
        )
    ).all()
    assert {d.action for d in denials} == {"resident.read", "resident.schedule.read"}


async def test_unknown_resident_is_404_for_staff(client: AsyncClient) -> None:
    headers = await login(client, "admin")
    r = await client.get(f"/api/v1/residents/{sid('resident', 'nope')}", headers=headers)
    assert r.status_code == 404


async def test_schedule_returns_real_seeded_records(client: AsyncClient) -> None:
    headers = await login(client, "family.nisha")
    start = agency_today()
    end = start + timedelta(days=13)
    r = await client.get(
        f"/api/v1/residents/{R['r01']}/schedule",
        params={"from": start.isoformat(), "to": end.isoformat()},
        headers=headers,
    )
    assert r.status_code == 200
    body = r.json()
    # r01 attends Mon-Fri, so two weeks contains exactly 10 center days.
    assert len(body["attendance"]) == 10
    assert all(a["status"] == "scheduled" for a in body["attendance"])
    assert len(body["transport"]) == 20  # pickup + dropoff per day
    assert {t["vehicle_name"] for t in body["transport"]} == {"Van A"}
    # Documented vegetarian: every reserved meal must carry the vegetarian tag.
    assert body["meals"] and all("vegetarian" in m["diet_tags"] for m in body["meals"])


async def test_schedule_respects_allergies(client: AsyncClient) -> None:
    """Savita (r04) has a documented peanut allergy: seeded breakfasts avoid the peanut dish."""
    headers = await login(client, "coord.meera")
    r = await client.get(f"/api/v1/residents/{R['r04']}/schedule", headers=headers)
    assert r.status_code == 200
    assert all("peanut" not in m["meal_name"].lower() for m in r.json()["meals"])


@pytest.mark.parametrize(
    "params",
    [{"from": "2026-12-10", "to": "2026-12-01"}, {"from": "2026-01-01", "to": "2026-03-01"}],
)
async def test_schedule_rejects_bad_ranges(client: AsyncClient, params: dict[str, str]) -> None:
    headers = await login(client, "admin")
    r = await client.get(f"/api/v1/residents/{R['r01']}/schedule", params=params, headers=headers)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_range"


async def test_resident_search(client: AsyncClient) -> None:
    headers = await login(client, "admin")
    r = await client.get("/api/v1/residents", params={"q": "mehta"}, headers=headers)
    assert {row["first_name"] for row in r.json()} == {"Harshad", "Kokila"}


async def test_residents_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/residents")).status_code == 401
