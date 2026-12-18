"""Persistence helpers used by graph nodes. Each helper commits immediately so the UI (via SSE)
and the audit trail see progress as it happens, independent of the LangGraph checkpoint."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import (
    ApprovalRequest,
    ApprovalStatus,
    Message,
    MessageRole,
    TaskStatus,
    Workflow,
    WorkflowEvent,
    WorkflowStatus,
    WorkflowTask,
)
from app.schemas.agents import ExecutionPlan, TaskOutcome

TERMINAL = {
    WorkflowStatus.COMPLETED,
    WorkflowStatus.PARTIALLY_COMPLETED,
    WorkflowStatus.FAILED,
    WorkflowStatus.REJECTED,
    WorkflowStatus.ESCALATED,
    WorkflowStatus.NEEDS_REVIEW,
}
RESTING = TERMINAL | {WorkflowStatus.AWAITING_CLARIFICATION, WorkflowStatus.AWAITING_APPROVAL}

SM = async_sessionmaker[AsyncSession]


async def emit(sm: SM, workflow_id: str | uuid.UUID, event_type: str, **payload: Any) -> int:
    async with sm() as s:
        ev = WorkflowEvent(
            workflow_id=uuid.UUID(str(workflow_id)), event_type=event_type, payload=payload
        )
        s.add(ev)
        await s.commit()
        return ev.id


async def set_status(sm: SM, workflow_id: str, status: WorkflowStatus, **fields: Any) -> None:
    values: dict[str, Any] = {"status": status, **fields}
    if status in TERMINAL:
        values["completed_at"] = datetime.now(UTC)
    async with sm() as s:
        await s.execute(
            update(Workflow).where(Workflow.id == uuid.UUID(workflow_id)).values(**values)
        )
        await s.commit()
    await emit(sm, workflow_id, "workflow_status", status=status.value)


async def add_message(
    sm: SM,
    workflow_id: str,
    content: str,
    *,
    payload: dict[str, Any] | None = None,
) -> None:
    async with sm() as s:
        wf = await s.get(Workflow, uuid.UUID(workflow_id))
        if wf is None or wf.conversation_id is None:
            return
        s.add(
            Message(
                conversation_id=wf.conversation_id,
                role=MessageRole.ASSISTANT,
                content=content,
                content_type="card" if payload else "text",
                payload=payload,
                workflow_id=wf.id,
            )
        )
        await s.commit()
    await emit(sm, workflow_id, "assistant_message", content=content, payload=payload)


async def save_plan(sm: SM, workflow_id: str, intent: str, plan: ExecutionPlan) -> dict[str, str]:
    """Stores the plan and (re)creates its task rows. Returns task_key -> task row id."""
    wid = uuid.UUID(workflow_id)
    async with sm() as s:
        await s.execute(
            update(Workflow)
            .where(Workflow.id == wid)
            .values(
                intent=intent,
                plan=plan.model_dump(mode="json"),
                resident_ids=[plan.resident_id],
            )
        )
        await s.execute(delete(WorkflowTask).where(WorkflowTask.workflow_id == wid))
        rows = [
            WorkflowTask(
                workflow_id=wid,
                task_key=t.task_id,
                agent=t.agent,
                description=t.description,
                inputs={"operation": t.operation.value},
                depends_on=t.depends_on,
                requires_approval=True,
            )
            for t in plan.tasks
        ]
        s.add_all(rows)
        await s.commit()
        return {r.task_key: str(r.id) for r in rows}


async def task_row_id(sm: SM, workflow_id: str, task_key: str) -> uuid.UUID | None:
    async with sm() as s:
        return await s.scalar(
            select(WorkflowTask.id).where(
                WorkflowTask.workflow_id == uuid.UUID(workflow_id),
                WorkflowTask.task_key == task_key,
            )
        )


async def update_task(
    sm: SM, workflow_id: str, task_key: str, status: TaskStatus, outcome: TaskOutcome | None = None
) -> None:
    values: dict[str, Any] = {"status": status}
    if outcome is not None:
        values["result"] = outcome.model_dump(mode="json")
        values["error"] = {"message": outcome.error} if outcome.error else None
    async with sm() as s:
        await s.execute(
            update(WorkflowTask)
            .where(
                WorkflowTask.workflow_id == uuid.UUID(workflow_id),
                WorkflowTask.task_key == task_key,
            )
            .values(**values)
        )
        await s.commit()


async def create_approval_request(
    sm: SM,
    workflow_id: str,
    user_id: str,
    plan_version: int,
    plan_hash: str,
    summary: dict[str, Any],
) -> str:
    async with sm() as s:
        # A new plan version supersedes any older pending request.
        await s.execute(
            update(ApprovalRequest)
            .where(
                ApprovalRequest.workflow_id == uuid.UUID(workflow_id),
                ApprovalRequest.status == ApprovalStatus.PENDING,
            )
            .values(status=ApprovalStatus.STALE)
        )
        req = ApprovalRequest(
            workflow_id=uuid.UUID(workflow_id),
            plan_version=plan_version,
            plan_hash=plan_hash,
            summary=summary,
            requested_for_user_id=uuid.UUID(user_id),
        )
        s.add(req)
        await s.commit()
        return str(req.id)


async def next_plan_version(sm: SM, workflow_id: str) -> int:
    async with sm() as s:
        wf = await s.get(Workflow, uuid.UUID(workflow_id))
        return (wf.plan_version if wf else 0) + 1
