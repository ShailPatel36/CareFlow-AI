"""Specialist agents (attendance, transportation, meals): a bounded tool-calling loop.

The model decides which of its *permitted* tools to call. The registry validates, authorizes and
runs each call. Proposed actions are taken only from successful `prepare_*` tool results and are
then checked against the plan (same resident, same date): a model can't slip in a change for a
different person or day.
"""

import asyncio
import json
import uuid
from typing import Any

from app.agents.llm import call_llm
from app.orchestration.deps import WorkflowDeps
from app.orchestration.store import emit
from app.providers.base import ChatMessage, ProviderError
from app.schemas.agents import (
    ExecutionPlan,
    PlanTask,
    ProposedAction,
    TaskOutcome,
    TaskStatusValue,
)
from app.tools.base import ToolContext

MAX_STEPS = 6


async def run_specialist(
    deps: WorkflowDeps,
    *,
    workflow_id: str,
    user_id: str,
    plan: ExecutionPlan,
    task: PlanTask,
    upstream: dict[str, TaskOutcome],
    task_db_id: uuid.UUID | None,
    wave: int,
) -> TaskOutcome:
    agent = task.agent
    ctx = ToolContext(
        sessionmaker=deps.sessionmaker,
        user_id=uuid.UUID(user_id),
        workflow_id=uuid.UUID(workflow_id),
        agent=agent,
        task_key=task.task_id,
        task_db_id=task_db_id,
        timeout_seconds=deps.settings.tool_timeout_seconds,
    )
    brief = {
        "task_id": task.task_id,
        "operation": task.operation.value,
        "description": task.description,
        "resident_id": str(plan.resident_id),
        "service_date": plan.service_date.isoformat(),
        "meal_types": plan.meal_types,
    }
    upstream_view = {
        k: {"agent": v.agent, "status": v.status.value, "summary": v.summary}
        for k, v in upstream.items()
    }
    messages = [
        ChatMessage(
            role="user",
            content=f"<task>{json.dumps(brief)}</task>\n"
            f"<upstream_results>{json.dumps(upstream_view)}</upstream_results>",
        )
    ]
    tools = deps.tools.specs_for(agent)
    actions: dict[str, ProposedAction] = {}
    rejected: list[str] = []
    calls = 0

    for _ in range(MAX_STEPS):
        try:
            resp = await call_llm(
                deps,
                workflow_id=workflow_id,
                agent=agent,
                messages=messages,
                tools=tools,
                context={**brief, "upstream": upstream_view},
            )
        except ProviderError as e:
            return TaskOutcome(
                task_id=task.task_id,
                agent=agent,
                status=TaskStatusValue.FAILED,
                error=str(e),
                tool_calls=calls,
                wave=wave,
            )
        if not resp.tool_calls:
            summary = (resp.text or "").strip()[:1000]
            if rejected:
                summary += f" ({len(rejected)} out-of-plan change(s) were discarded.)"
            return TaskOutcome(
                task_id=task.task_id,
                agent=agent,
                status=TaskStatusValue.SUCCEEDED,
                summary=summary,
                proposed_actions=list(actions.values()),
                tool_calls=calls,
                wave=wave,
            )

        messages.append(
            ChatMessage(
                role="assistant",
                content=resp.text,
                tool_calls=resp.tool_calls,
                raw=resp.raw_message,
            )
        )
        # Calls from one model turn are independent: run them concurrently.
        results = await asyncio.gather(
            *(deps.tools.execute(c.name, c.args, ctx) for c in resp.tool_calls)
        )
        for call, result in zip(resp.tool_calls, results, strict=True):
            calls += 1
            await emit(
                deps.sessionmaker,
                workflow_id,
                "tool_call",
                task_id=task.task_id,
                agent=agent,
                tool=call.name,
                ok=result.ok,
                error=result.error,
                proposed=len(result.proposed_actions),
            )
            for a in result.proposed_actions:
                if a.resident_id == plan.resident_id and a.service_date == plan.service_date:
                    actions[a.action_id] = a
                else:
                    rejected.append(a.action_id)
            messages.append(
                ChatMessage(
                    role="tool",
                    tool_call_id=call.id,
                    tool_name=call.name,
                    tool_result=result.model_dump(mode="json"),
                )
            )

    return TaskOutcome(
        task_id=task.task_id,
        agent=agent,
        status=TaskStatusValue.FAILED,
        error=f"stopped after {MAX_STEPS} steps without finishing",
        tool_calls=calls,
        wave=wave,
    )


def actions_payload(actions: list[ProposedAction]) -> list[dict[str, Any]]:
    return [a.model_dump(mode="json") for a in actions]
