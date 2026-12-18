"""Supervisor agent: turns a request into a validated plan, and writes the plan summary."""

import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy import select

from app.agents.i18n import describe_action, format_date, t
from app.agents.llm import call_llm
from app.core.time import agency_today
from app.models import Resident, ResidentFamilyLink, Role, User
from app.orchestration.deps import WorkflowDeps
from app.providers.base import ChatMessage, ProviderError
from app.schemas.agents import ProposedAction, SupervisorDecision
from app.security.policies import accessible_resident_ids_query


async def resident_context(deps: WorkflowDeps, user_id: str) -> list[dict[str, Any]]:
    """Residents this user may act for, with how they relate to the user ("father")."""
    async with deps.sessionmaker() as s:
        user = await s.get(User, uuid.UUID(user_id))
        if user is None or not user.is_active:
            return []
        q = select(Resident).where(Resident.is_active.is_(True)).order_by(Resident.first_name)
        allowed = accessible_resident_ids_query(user)
        if allowed is not None:
            q = q.where(Resident.id.in_(allowed))
        residents = (await s.scalars(q)).all()
        relations: dict[uuid.UUID, str | None] = {}
        if user.role is Role.FAMILY:
            links = await s.scalars(
                select(ResidentFamilyLink).where(ResidentFamilyLink.user_id == user.id)
            )
            relations = {link.resident_id: link.resident_relationship for link in links}
    return [
        {
            "id": str(r.id),
            "name": r.full_name,
            "first_name": r.first_name,
            "relationship": relations.get(r.id),
        }
        for r in residents
    ]


async def decide(
    deps: WorkflowDeps, state: dict[str, Any], residents: list[dict[str, Any]]
) -> SupervisorDecision:
    today = agency_today()
    ctx = {
        "today": today.isoformat(),
        "weekday": today.strftime("%A"),
        "language": state["language"],
        "residents": residents,
        "request_text": state["request_text"],
        "clarifications": state.get("clarifications", []),
    }
    content = (
        "<context>"
        + json.dumps({k: ctx[k] for k in ("today", "weekday", "language", "residents")})
        + "</context>\n<user_request>"
        + state["request_text"]
        + "</user_request>\n<clarifications>"
        + json.dumps(ctx["clarifications"], ensure_ascii=False)
        + "</clarifications>"
    )
    resp = await call_llm(
        deps,
        workflow_id=state["workflow_id"],
        agent="supervisor",
        messages=[ChatMessage(role="user", content=content)],
        response_schema=SupervisorDecision,
        context=ctx,
    )
    assert isinstance(resp.parsed, SupervisorDecision)
    return resp.parsed


def template_summary(
    lang: str,
    resident_name: str,
    service_date: date,
    actions: list[ProposedAction],
    failed_agents: list[str],
) -> str:
    from app.agents.i18n import word

    lines = [t("plan_header", lang, name=resident_name, date=format_date(service_date, lang))]
    lines += [f"• {describe_action(a.kind.value, a.details, lang)}" for a in actions]
    lines += [t("plan_partial", lang, what=word(f, lang)) for f in failed_agents]
    lines.append(t("plan_footer", lang))
    return "\n".join(lines)


async def summarize_plan(
    deps: WorkflowDeps,
    *,
    workflow_id: str,
    lang: str,
    resident_name: str,
    service_date: date,
    actions: list[ProposedAction],
    failed_agents: list[str],
) -> str:
    """LLM-written summary; falls back to the template if the model fails. The approval card is
    always rendered from the actions themselves, so the text can't change what gets approved."""
    facts = {
        "language": lang,
        "resident_name": resident_name,
        "service_date": service_date.isoformat(),
        "actions": [{"kind": a.kind.value, "details": a.details} for a in actions],
        "failed_agents": failed_agents,
    }
    try:
        resp = await call_llm(
            deps,
            workflow_id=workflow_id,
            agent="supervisor",
            prompt_agent="supervisor_response",
            messages=[ChatMessage(role="user", content=f"<facts>{json.dumps(facts)}</facts>")],
            context=facts,
        )
        if resp.text and resp.text.strip():
            return resp.text.strip()
    except ProviderError:
        pass
    return template_summary(lang, resident_name, service_date, actions, failed_agents)
