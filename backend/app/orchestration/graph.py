"""The supervisor-led LangGraph workflow (Phase 2 vertical slice).

    START → intake ─(emergency/clinical)→ handoff → END
              │
              ▼
            plan ─(missing info)→ ask_clarification → await_clarification ⏸ → plan
              │ ─(unsupported / no access / failure)→ respond → END
              ▼
          schedule ⇄ run_task (xN) (one wave per dependency level; tasks in a wave run in
              │                     parallel via Send)
              ▼
           present ─(no changes)→ respond → END
              ▼
        await_approval ⏸        (Phase 3 resumes here: execute → notify → respond)

State is plain JSON and checkpointed in Postgres after every step, so an interrupted workflow
(clarification, approval, or a process restart) continues from where it stopped.
"""

import operator
import uuid
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Send, interrupt
from pydantic import ValidationError
from sqlalchemy import select

from app.agents import supervisor
from app.agents.i18n import format_date, t
from app.agents.safety import screen
from app.agents.specialist import run_specialist
from app.core.time import agency_today
from app.models import AgentExecution, AuditDecision, TaskStatus, WorkflowStatus
from app.orchestration import store
from app.orchestration.deps import WorkflowDeps
from app.providers.base import ProviderError
from app.schemas.agents import (
    ExecutionPlan,
    IntentKind,
    OutOfScopeCategory,
    PlanTask,
    TaskOutcome,
    TaskStatusValue,
    plan_hash,
)
from app.services.audit import record_audit


def _merge(a: dict[str, Any] | None, b: dict[str, Any] | None) -> dict[str, Any]:
    return {**(a or {}), **(b or {})}


class WorkflowState(TypedDict, total=False):
    workflow_id: str
    user_id: str
    language: str
    request_text: str
    clarifications: list[dict[str, str]]
    pending_question: str | None
    iterations: int
    outcome: str | None  # routing label set by a node
    error: str | None
    decision: dict[str, Any] | None
    plan: dict[str, Any] | None
    resident_name: str | None
    task_results: Annotated[dict[str, dict[str, Any]], _merge]
    dispatch: list[str]
    wave: int
    waves: Annotated[list[list[str]], operator.add]
    approval: dict[str, Any] | None
    approval_decision: dict[str, Any] | None


class TaskPayload(TypedDict):
    workflow_id: str
    user_id: str
    plan: dict[str, Any]
    task: dict[str, Any]
    upstream: dict[str, dict[str, Any]]
    wave: int


Ctx = Runtime[WorkflowDeps]


# --------------------------------------------------------------------------- nodes


async def intake(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    deps = runtime.context
    await store.emit(
        deps.sessionmaker, state["workflow_id"], "workflow_started", language=state["language"]
    )
    category = screen(state["request_text"])
    if category is not None:
        return {"outcome": f"handoff:{category.value}"}
    return {"outcome": None}


async def plan(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    deps = runtime.context
    wf, lang = state["workflow_id"], state["language"]
    residents = await supervisor.resident_context(deps, state["user_id"])
    try:
        decision = await supervisor.decide(deps, dict(state), residents)
    except ProviderError as e:
        return {"outcome": "failed", "error": str(e)}

    base: dict[str, Any] = {"decision": decision.model_dump(mode="json")}
    if decision.intent is IntentKind.OUT_OF_SCOPE:
        cat = decision.out_of_scope_category or OutOfScopeCategory.OTHER
        return {**base, "outcome": f"handoff:{cat.value}"}
    if decision.intent is IntentKind.UNSUPPORTED:
        return {**base, "outcome": "unsupported"}
    if not residents:
        return {**base, "outcome": "no_access"}

    if decision.missing_information:
        missing = decision.missing_information[0]
        question = decision.clarification_question or (
            t("ask_resident", lang, names=", ".join(r["name"] for r in residents))
            if missing == "resident"
            else t("ask_date", lang)
            if missing == "date"
            else t("ask_request", lang)
        )
        return {**base, "outcome": "clarify", "pending_question": question}

    allowed = {r["id"]: r["name"] for r in residents}
    if decision.resident_id is None or str(decision.resident_id) not in allowed:
        # The model named a resident outside the user's access list: refuse, and audit it.
        async with deps.sessionmaker() as s:
            await record_audit(
                s,
                actor_user_id=uuid.UUID(state["user_id"]),
                action="workflow.plan",
                entity_type="resident",
                entity_id=str(decision.resident_id),
                decision=AuditDecision.DENIED,
                reason=f"supervisor proposed an inaccessible resident (workflow={wf})",
                commit=True,
            )
        return {**base, "outcome": "no_access"}
    if decision.service_date is None:
        return {**base, "outcome": "clarify", "pending_question": t("ask_date", lang)}
    if decision.service_date < agency_today():
        return {**base, "outcome": "clarify", "pending_question": t("ask_past_date", lang)}
    if not decision.tasks:
        return {**base, "outcome": "clarify", "pending_question": t("ask_request", lang)}

    try:
        execution_plan = ExecutionPlan(
            resident_id=decision.resident_id,
            service_date=decision.service_date,
            meal_types=list(decision.meal_types),
            tasks=decision.tasks,
        )
    except ValidationError as e:
        return {
            **base,
            "outcome": "failed",
            "error": f"invalid plan: {e.errors(include_url=False)}",
        }

    await store.save_plan(deps.sessionmaker, wf, decision.intent.value, execution_plan)
    await store.emit(
        deps.sessionmaker,
        wf,
        "plan_created",
        resident_id=str(execution_plan.resident_id),
        resident_name=allowed[str(execution_plan.resident_id)],
        service_date=execution_plan.service_date.isoformat(),
        tasks=[task.model_dump(mode="json") for task in execution_plan.tasks],
    )
    return {
        **base,
        "outcome": "planned",
        "plan": execution_plan.model_dump(mode="json"),
        "resident_name": allowed[str(execution_plan.resident_id)],
        "wave": 0,
    }


async def ask_clarification(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    deps = runtime.context
    if state.get("iterations", 0) >= deps.settings.max_workflow_iterations:
        return {"outcome": "too_many_rounds"}
    question = state.get("pending_question") or t("ask_request", state["language"])
    await store.add_message(
        deps.sessionmaker,
        state["workflow_id"],
        question,
        payload={"type": "clarification", "question": question},
    )
    await store.set_status(
        deps.sessionmaker, state["workflow_id"], WorkflowStatus.AWAITING_CLARIFICATION
    )
    return {"outcome": "asked"}


async def await_clarification(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    # Pauses here; the checkpoint is saved. Resumed by the user's next message (Command(resume=)).
    answer = interrupt({"type": "clarification", "question": state.get("pending_question")})
    deps = runtime.context
    await store.set_status(deps.sessionmaker, state["workflow_id"], WorkflowStatus.PLANNING)
    await store.emit(deps.sessionmaker, state["workflow_id"], "clarification_received")
    return {
        "clarifications": [
            *state.get("clarifications", []),
            {"question": state.get("pending_question") or "", "answer": str(answer)},
        ],
        "iterations": state.get("iterations", 0) + 1,
        "pending_question": None,
        "outcome": None,
    }


async def schedule(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    """Decide the next wave: tasks whose dependencies all succeeded. Tasks depending on a failed
    or skipped task are marked skipped instead of being run on bad inputs."""
    deps = runtime.context
    p = ExecutionPlan.model_validate(state["plan"])
    results = {k: TaskOutcome.model_validate(v) for k, v in state.get("task_results", {}).items()}
    skipped: dict[str, Any] = {}
    changed = True
    while changed:
        changed = False
        for task in p.tasks:
            if task.task_id in results:
                continue
            bad = [
                d
                for d in task.depends_on
                if d in results and results[d].status is not TaskStatusValue.SUCCEEDED
            ]
            if bad:
                outcome = TaskOutcome(
                    task_id=task.task_id,
                    agent=task.agent,
                    status=TaskStatusValue.SKIPPED,
                    error=f"skipped because {', '.join(bad)} did not succeed",
                )
                results[task.task_id] = outcome
                skipped[task.task_id] = outcome.model_dump(mode="json")
                await store.update_task(
                    deps.sessionmaker,
                    state["workflow_id"],
                    task.task_id,
                    TaskStatus.SKIPPED,
                    outcome,
                )
                changed = True
    done = {k for k, v in results.items() if v.status is TaskStatusValue.SUCCEEDED}
    ready = [
        task.task_id
        for task in p.tasks
        if task.task_id not in results and set(task.depends_on) <= done
    ]
    wave = state.get("wave", 0) + 1
    if ready:
        await store.emit(
            deps.sessionmaker, state["workflow_id"], "tasks_dispatched", wave=wave, task_ids=ready
        )
    return {
        "task_results": skipped,
        "dispatch": ready,
        "wave": wave,
        "waves": [ready] if ready else [],
    }


def route_tasks(state: WorkflowState) -> list[Send] | str:
    if not state.get("dispatch"):
        return "present"
    p = ExecutionPlan.model_validate(state["plan"])
    by_id = {task.task_id: task for task in p.tasks}
    results = state.get("task_results", {})
    return [
        Send(
            "run_task",
            TaskPayload(
                workflow_id=state["workflow_id"],
                user_id=state["user_id"],
                plan=state["plan"] or {},
                task=by_id[tid].model_dump(mode="json"),
                upstream={d: results[d] for d in by_id[tid].depends_on if d in results},
                wave=state.get("wave", 0),
            ),
        )
        for tid in state["dispatch"]
    ]


async def run_task(payload: TaskPayload, runtime: Ctx) -> dict[str, Any]:
    deps = runtime.context
    wf = payload["workflow_id"]
    task = PlanTask.model_validate(payload["task"])
    await store.update_task(deps.sessionmaker, wf, task.task_id, TaskStatus.RUNNING)
    await store.emit(
        deps.sessionmaker,
        wf,
        "task_started",
        task_id=task.task_id,
        agent=task.agent,
        wave=payload["wave"],
    )
    outcome = await run_specialist(
        deps,
        workflow_id=wf,
        user_id=payload["user_id"],
        plan=ExecutionPlan.model_validate(payload["plan"]),
        task=task,
        upstream={k: TaskOutcome.model_validate(v) for k, v in payload["upstream"].items()},
        task_db_id=await store.task_row_id(deps.sessionmaker, wf, task.task_id),
        wave=payload["wave"],
    )
    status = (
        TaskStatus.SUCCEEDED if outcome.status is TaskStatusValue.SUCCEEDED else TaskStatus.FAILED
    )
    await store.update_task(deps.sessionmaker, wf, task.task_id, status, outcome)
    await store.emit(
        deps.sessionmaker,
        wf,
        "task_completed",
        task_id=task.task_id,
        agent=task.agent,
        status=outcome.status.value,
        proposed=len(outcome.proposed_actions),
        summary=outcome.summary,
        error=outcome.error,
    )
    return {"task_results": {task.task_id: outcome.model_dump(mode="json")}}


async def present(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    deps = runtime.context
    wf, lang = state["workflow_id"], state["language"]
    p = ExecutionPlan.model_validate(state["plan"])
    outcomes = [TaskOutcome.model_validate(v) for v in state.get("task_results", {}).values()]
    actions = [a for o in sorted(outcomes, key=lambda o: o.task_id) for a in o.proposed_actions]
    failed = sorted({o.agent for o in outcomes if o.status is not TaskStatusValue.SUCCEEDED})

    if not actions:
        return {
            "outcome": "failed" if failed else "nothing_to_change",
            "error": "; ".join(o.error or "" for o in outcomes if o.error) or None,
        }

    version = await store.next_plan_version(deps.sessionmaker, wf)
    digest = plan_hash(actions)
    text = await supervisor.summarize_plan(
        deps,
        workflow_id=wf,
        lang=lang,
        resident_name=state.get("resident_name") or "",
        service_date=p.service_date,
        actions=actions,
        failed_agents=failed,
    )
    async with deps.sessionmaker() as s:
        simulated = bool(
            await s.scalar(
                select(AgentExecution.id)
                .where(
                    AgentExecution.workflow_id == uuid.UUID(wf),
                    AgentExecution.is_simulated.is_(True),
                )
                .limit(1)
            )
        )
    from app.agents.i18n import describe_action

    card = {
        "type": "plan",
        "workflow_id": wf,
        "plan_version": version,
        "plan_hash": digest,
        "resident_id": str(p.resident_id),
        "resident_name": state.get("resident_name"),
        "service_date": p.service_date.isoformat(),
        "actions": [
            {**a.model_dump(mode="json"), "label": describe_action(a.kind.value, a.details, lang)}
            for a in actions
        ],
        "incomplete_agents": failed,
        "simulated": simulated,
        "approval_available_in": "Phase 3",
    }
    await store.create_approval_request(
        deps.sessionmaker, wf, state["user_id"], version, digest, card
    )
    await store.set_status(
        deps.sessionmaker,
        wf,
        WorkflowStatus.AWAITING_APPROVAL,
        plan_version=version,
        plan_hash=digest,
        final_response=text,
    )
    await store.add_message(deps.sessionmaker, wf, text, payload=card)
    await store.emit(
        deps.sessionmaker,
        wf,
        "approval_requested",
        plan_version=version,
        plan_hash=digest,
        actions=len(actions),
    )
    return {
        "outcome": "awaiting_approval",
        "approval": {"plan_version": version, "plan_hash": digest},
    }


async def await_approval(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    # Phase 3 resumes this interrupt with the user's decision and continues to execution.
    decision = interrupt({"type": "approval", **(state.get("approval") or {})})
    return {"approval_decision": decision if isinstance(decision, dict) else {"raw": decision}}


async def handoff(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    deps = runtime.context
    category = (state.get("outcome") or "handoff:other").split(":", 1)[1]
    key = {"emergency": "emergency", "clinical": "clinical"}.get(category, "other_scope")
    text = t(key, state["language"])
    await store.add_message(
        deps.sessionmaker,
        state["workflow_id"],
        text,
        payload={"type": "handoff", "category": category, "emergency": category == "emergency"},
    )
    status = (
        WorkflowStatus.ESCALATED
        if category in ("emergency", "clinical")
        else WorkflowStatus.COMPLETED
    )
    await store.set_status(deps.sessionmaker, state["workflow_id"], status, final_response=text)
    return {}


_RESPOND: dict[str, tuple[str, WorkflowStatus]] = {
    "unsupported": ("unsupported", WorkflowStatus.COMPLETED),
    "no_access": ("no_access", WorkflowStatus.REJECTED),
    "failed": ("failed", WorkflowStatus.FAILED),
    "too_many_rounds": ("too_many_rounds", WorkflowStatus.NEEDS_REVIEW),
    "nothing_to_change": ("nothing_to_change", WorkflowStatus.COMPLETED),
}


async def respond(state: WorkflowState, runtime: Ctx) -> dict[str, Any]:
    deps = runtime.context
    lang = state["language"]
    key, status = _RESPOND.get(state.get("outcome") or "failed", _RESPOND["failed"])
    if key == "nothing_to_change":
        p = ExecutionPlan.model_validate(state["plan"])
        text = t(
            key, lang, name=state.get("resident_name") or "", date=format_date(p.service_date, lang)
        )
    else:
        text = t(key, lang)
    await store.add_message(deps.sessionmaker, state["workflow_id"], text)
    error = {"message": state["error"]} if state.get("error") else None
    await store.set_status(
        deps.sessionmaker, state["workflow_id"], status, final_response=text, error=error
    )
    return {}


# --------------------------------------------------------------------------- routing


def route_after_intake(state: WorkflowState) -> str:
    return "handoff" if (state.get("outcome") or "").startswith("handoff") else "plan"


def route_after_plan(state: WorkflowState) -> str:
    outcome = state.get("outcome") or "failed"
    if outcome.startswith("handoff"):
        return "handoff"
    return {"clarify": "ask_clarification", "planned": "schedule"}.get(outcome, "respond")


def route_after_ask(state: WorkflowState) -> str:
    return "await_clarification" if state.get("outcome") == "asked" else "respond"


def route_after_present(state: WorkflowState) -> str:
    return "await_approval" if state.get("outcome") == "awaiting_approval" else "respond"


def build_graph() -> StateGraph[WorkflowState, WorkflowDeps, WorkflowState, WorkflowState]:
    g = StateGraph(WorkflowState, context_schema=WorkflowDeps)
    g.add_node("intake", intake)
    g.add_node("plan", plan)
    g.add_node("ask_clarification", ask_clarification)
    g.add_node("await_clarification", await_clarification)
    g.add_node("schedule", schedule)
    # run_task receives Send payloads (TaskPayload), not the graph state. This is LangGraph's
    # documented map-reduce pattern; its typed overloads just don't model a different input type.
    g.add_node("run_task", run_task, input_schema=TaskPayload)  # type: ignore[call-overload]
    g.add_node("present", present)
    g.add_node("await_approval", await_approval)
    g.add_node("handoff", handoff)
    g.add_node("respond", respond)

    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", route_after_intake, ["handoff", "plan"])
    g.add_conditional_edges(
        "plan", route_after_plan, ["handoff", "ask_clarification", "schedule", "respond"]
    )
    g.add_conditional_edges(
        "ask_clarification", route_after_ask, ["await_clarification", "respond"]
    )
    g.add_edge("await_clarification", "plan")
    g.add_conditional_edges("schedule", route_tasks, ["run_task", "present"])
    g.add_edge("run_task", "schedule")
    g.add_conditional_edges("present", route_after_present, ["await_approval", "respond"])
    g.add_edge("await_approval", END)
    g.add_edge("handoff", END)
    g.add_edge("respond", END)
    return g


def initial_state(workflow_id: str, user_id: str, language: str, text: str) -> WorkflowState:
    return WorkflowState(
        workflow_id=workflow_id,
        user_id=user_id,
        language=language,
        request_text=text,
        clarifications=[],
        iterations=0,
        task_results={},
        wave=0,
        waves=[],
    )
