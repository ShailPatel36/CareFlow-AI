"""Tool-layer guarantees and the conversation / workflow / SSE API."""

import json
import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import agency_today
from app.models import AuditDecision, AuditLog, ToolExecution, Workflow, WorkflowStatus
from app.orchestration.deps import WorkflowDeps
from app.orchestration.runner import WorkflowRunner
from app.tools.base import ToolContext
from tests.conftest import login, sid

pytestmark = pytest.mark.integration


async def _tool_ctx(deps: WorkflowDeps, user_key: str, agent: str) -> ToolContext:
    async with deps.sessionmaker() as s:
        wf = Workflow(user_id=sid("user", user_key), request_text="tool test")
        s.add(wf)
        await s.commit()
        return ToolContext(
            sessionmaker=deps.sessionmaker,
            user_id=sid("user", user_key),
            workflow_id=wf.id,
            agent=agent,
            task_key="t1",
        )


async def test_agent_cannot_call_another_agents_tool(
    deps: WorkflowDeps, cleanup: list[uuid.UUID]
) -> None:
    ctx = await _tool_ctx(deps, "family.nisha", "meals")
    cleanup.append(ctx.workflow_id)
    result = await deps.tools.execute(
        "prepare_ride_cancellation",
        {"resident_id": str(sid("resident", "r01")), "service_date": str(agency_today())},
        ctx,
    )
    assert not result.ok and "not permitted" in (result.error or "")
    async with deps.sessionmaker() as s:
        row = await s.scalar(
            select(ToolExecution).where(ToolExecution.workflow_id == ctx.workflow_id)
        )
        assert row is not None and row.tool_name == "prepare_ride_cancellation"
        assert row.status.value == "failed"


async def test_tool_reauthorizes_the_resident(deps: WorkflowDeps, cleanup: list[uuid.UUID]) -> None:
    ctx = await _tool_ctx(deps, "family.nisha", "meals")
    cleanup.append(ctx.workflow_id)
    george = sid("resident", "r07")
    result = await deps.tools.execute(
        "get_meal_reservations",
        {"resident_id": str(george), "service_date": str(agency_today())},
        ctx,
    )
    assert not result.ok and result.data is None
    async with deps.sessionmaker() as s:
        audit = await s.scalar(
            select(AuditLog).where(
                AuditLog.action == "tool.get_meal_reservations",
                AuditLog.entity_id == str(george),
                AuditLog.decision == AuditDecision.DENIED,
            )
        )
        assert audit is not None


async def test_tool_arguments_are_validated(deps: WorkflowDeps, cleanup: list[uuid.UUID]) -> None:
    ctx = await _tool_ctx(deps, "family.nisha", "attendance")
    cleanup.append(ctx.workflow_id)
    result = await deps.tools.execute(
        "get_attendance_schedule",
        {
            "resident_id": str(sid("resident", "r01")),
            "from_date": "2026-01-01",
            "to_date": "2026-03-01",
            "sql": "DROP TABLE users",
        },
        ctx,
    )
    assert not result.ok and "invalid arguments" in (result.error or "")


async def test_prepare_tools_refuse_past_dates(
    deps: WorkflowDeps, cleanup: list[uuid.UUID]
) -> None:
    ctx = await _tool_ctx(deps, "family.nisha", "attendance")
    cleanup.append(ctx.workflow_id)
    result = await deps.tools.execute(
        "prepare_attendance_update",
        {
            "resident_id": str(sid("resident", "r01")),
            "service_date": str(agency_today() - timedelta(days=1)),
        },
        ctx,
    )
    assert not result.ok and "past" in (result.error or "")


# --------------------------------------------------------------------------- API


async def test_conversation_flow_over_http_with_sse(
    live_client: AsyncClient, runner: WorkflowRunner
) -> None:
    headers = await login(live_client, "family.nisha")
    conv = (await live_client.post("/api/v1/conversations", json={}, headers=headers)).json()

    r = await live_client.post(
        f"/api/v1/conversations/{conv['id']}/messages",
        json={"content": "My mother won't attend day care"},
        headers=headers,
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["resumed"] is False
    wf_id = body["workflow_id"]
    await runner.wait(wf_id)

    # SSE: replays all events and closes once the run segment has ended.
    async with live_client.stream("GET", f"/api/v1/workflows/{wf_id}/events", headers=headers) as s:
        assert s.headers["content-type"].startswith("text/event-stream")
        types = [
            json.loads(line[5:])["type"]
            async for line in s.aiter_lines()
            if line.startswith("data:")
        ]
    assert types[0] == "workflow_started" and types[-1] == "stream_end"
    assert "assistant_message" in types

    # Answer the clarification in the same conversation: resumes the same workflow.
    day = agency_today() + timedelta(days=1)
    while day.weekday() > 4:
        day += timedelta(days=1)
    r = await live_client.post(
        f"/api/v1/conversations/{conv['id']}/messages",
        json={"content": day.isoformat()},
        headers=headers,
    )
    assert r.json()["resumed"] is True and r.json()["workflow_id"] == wf_id
    await runner.wait(wf_id)

    detail = (await live_client.get(f"/api/v1/workflows/{wf_id}", headers=headers)).json()
    assert detail["status"] == "awaiting_approval"
    assert detail["pending_approval"]["plan_hash"] == detail["plan_hash"]
    assert {t["task_key"] for t in detail["tasks"]} == {"t1", "t2", "t3"}
    assert detail["agent_calls"] and all(c["is_simulated"] for c in detail["agent_calls"])

    msgs = (
        await live_client.get(f"/api/v1/conversations/{conv['id']}/messages", headers=headers)
    ).json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[-1]["payload"]["type"] == "plan"

    # Another family member can see neither the conversation nor the workflow.
    other = await login(live_client, "family.sarah")
    assert (await live_client.get(f"/api/v1/workflows/{wf_id}", headers=other)).status_code == 404
    assert (
        await live_client.get(f"/api/v1/conversations/{conv['id']}/messages", headers=other)
    ).status_code == 404
    assert (
        await live_client.post(
            f"/api/v1/conversations/{conv['id']}/messages", json={"content": "hi"}, headers=other
        )
    ).status_code == 404
    # A coordinator can oversee it.
    coord = await login(live_client, "coord.meera")
    assert (await live_client.get(f"/api/v1/workflows/{wf_id}", headers=coord)).status_code == 200


async def test_second_message_while_running_is_rejected(
    live_client: AsyncClient, sm: async_sessionmaker[AsyncSession]
) -> None:
    headers = await login(live_client, "family.nisha")
    conv = (await live_client.post("/api/v1/conversations", json={}, headers=headers)).json()
    async with sm() as s:
        s.add(
            Workflow(
                conversation_id=uuid.UUID(conv["id"]),
                user_id=sid("user", "family.nisha"),
                status=WorkflowStatus.PLANNING,
                request_text="busy",
            )
        )
        await s.commit()
    r = await live_client.post(
        f"/api/v1/conversations/{conv['id']}/messages", json={"content": "another"}, headers=headers
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "workflow_in_progress"


async def test_message_validation(live_client: AsyncClient) -> None:
    headers = await login(live_client, "family.nisha")
    conv = (await live_client.post("/api/v1/conversations", json={}, headers=headers)).json()
    for bad in ({"content": ""}, {"content": "x" * 2001}, {"content": "hi", "role": "system"}):
        r = await live_client.post(
            f"/api/v1/conversations/{conv['id']}/messages", json=bad, headers=headers
        )
        assert r.status_code == 422, bad
