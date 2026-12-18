"""Typed contracts between agents and the backend.

Everything an LLM produces is parsed into one of these models before the system acts on it.
Anything that does not validate is retried (bounded) or turned into a clarification, never
executed. Proposed actions are built by backend `prepare_*` tools from real database rows, not
by the model, so an LLM cannot invent a booking id.
"""

import hashlib
import json
import uuid
from datetime import date
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AgentName = Literal["attendance", "transportation", "meals"]


class Operation(StrEnum):
    MARK_ABSENT = "mark_absent"
    CANCEL_TRANSPORT = "cancel_transport"
    CANCEL_MEALS = "cancel_meals"


OPERATION_AGENT: dict[Operation, str] = {
    Operation.MARK_ABSENT: "attendance",
    Operation.CANCEL_TRANSPORT: "transportation",
    Operation.CANCEL_MEALS: "meals",
}


class IntentKind(StrEnum):
    SCHEDULE_CHANGE = "schedule_change"  # absence / ride / meal changes (supported now)
    UNSUPPORTED = "unsupported"  # in the care domain but not available yet
    OUT_OF_SCOPE = "out_of_scope"  # clinical, emergency or unrelated: hand off to humans


class OutOfScopeCategory(StrEnum):
    EMERGENCY = "emergency"
    CLINICAL = "clinical"
    OTHER = "other"


class PlanTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(pattern=r"^t[0-9]{1,2}$", description="Short id such as t1")
    agent: AgentName
    operation: Operation
    description: str = Field(max_length=300)
    depends_on: list[str] = Field(default_factory=list, description="task_ids this task needs")


class SupervisorDecision(BaseModel):
    """The supervisor's structured output: intent, the resolved resident/date, and a plan."""

    model_config = ConfigDict(extra="forbid")

    intent: IntentKind
    out_of_scope_category: OutOfScopeCategory | None = None
    resident_id: uuid.UUID | None = Field(
        default=None, description="Must be one of the residents listed in the context"
    )
    service_date: date | None = None
    meal_types: list[Literal["breakfast", "lunch"]] = Field(
        default_factory=list, description="Empty means all meals that day"
    )
    tasks: list[PlanTask] = Field(default_factory=list, max_length=6)
    missing_information: list[Literal["resident", "date", "request"]] = Field(default_factory=list)
    clarification_question: str | None = Field(default=None, max_length=500)
    rationale: str = Field(default="", max_length=500)


class TaskStatusValue(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class ActionKind(StrEnum):
    ATTENDANCE_MARK_ABSENT = "attendance.mark_absent"
    TRANSPORT_CANCEL_BOOKING = "transport.cancel_booking"
    MEAL_CANCEL_RESERVATION = "meal.cancel_reservation"


class ProposedAction(BaseModel):
    """One concrete change, built by a prepare_* tool from a real row. Nothing is applied until
    a human approves the exact plan version that contains it (Phase 3)."""

    model_config = ConfigDict(extra="forbid")

    action_id: str
    task_id: str
    agent: str
    kind: ActionKind
    resident_id: uuid.UUID
    target_id: uuid.UUID
    service_date: date
    before: dict[str, Any]
    after: dict[str, Any]
    details: dict[str, Any] = Field(default_factory=dict)  # display facts (vehicle, meal name)


class ToolResult(BaseModel):
    ok: bool
    data: Any = None
    error: str | None = None
    proposed_actions: list[ProposedAction] = Field(default_factory=list)


class TaskOutcome(BaseModel):
    task_id: str
    agent: str
    status: TaskStatusValue
    summary: str = ""
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    tool_calls: int = 0
    error: str | None = None
    wave: int = 0


class ExecutionPlan(BaseModel):
    resident_id: uuid.UUID
    service_date: date
    meal_types: list[str] = Field(default_factory=list)
    tasks: list[PlanTask]

    @model_validator(mode="after")
    def _valid_dag(self) -> "ExecutionPlan":
        ids = [t.task_id for t in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate task_id")
        if not ids:
            raise ValueError("plan has no tasks")
        known = set(ids)
        for t in self.tasks:
            if OPERATION_AGENT[t.operation] != t.agent:
                raise ValueError(f"{t.task_id}: {t.operation} cannot be done by {t.agent}")
            if missing := set(t.depends_on) - known:
                raise ValueError(f"{t.task_id} depends on unknown {sorted(missing)}")
            if t.task_id in t.depends_on:
                raise ValueError(f"{t.task_id} depends on itself")
        # Kahn's algorithm: every task must be reachable without a cycle.
        remaining = {t.task_id: set(t.depends_on) for t in self.tasks}
        while remaining:
            ready = [k for k, deps in remaining.items() if not deps]
            if not ready:
                raise ValueError("plan has a dependency cycle")
            for k in ready:
                remaining.pop(k)
            for deps in remaining.values():
                deps.difference_update(ready)
        return self

    def ready_tasks(self, done: set[str]) -> list[PlanTask]:
        return [t for t in self.tasks if t.task_id not in done and set(t.depends_on) <= done]


def plan_hash(actions: list[ProposedAction]) -> str:
    """Stable fingerprint of exactly what would change. Approval is bound to this value, so any
    change to the proposed actions requires a fresh approval."""
    canonical = sorted(
        (
            a.kind.value,
            str(a.target_id),
            a.service_date.isoformat(),
            json.dumps(a.after, sort_keys=True),
        )
        for a in actions
    )
    return hashlib.sha256(json.dumps(canonical).encode()).hexdigest()
