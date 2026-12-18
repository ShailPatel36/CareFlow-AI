"""Conversation and workflow use cases. Ownership is checked on every call; staff-wide roles
(admin, coordinator) may read any workflow for oversight but only post in their own threads."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.i18n import detect_language
from app.core.errors import ConflictError, NotFoundError
from app.models import (
    AgentExecution,
    ApprovalRequest,
    ApprovalStatus,
    Conversation,
    Message,
    MessageRole,
    User,
    Workflow,
    WorkflowStatus,
    WorkflowTask,
)
from app.orchestration.runner import WorkflowRunner
from app.schemas.conversations import (
    AgentCallOut,
    MessageOut,
    PostMessageResult,
    TaskOut,
    WorkflowDetail,
)
from app.security.policies import STAFF_WIDE_ROLES

DEFAULT_TITLE = "New conversation"
IN_PROGRESS = {WorkflowStatus.PLANNING, WorkflowStatus.EXECUTING}


async def create(session: AsyncSession, user: User, title: str | None) -> Conversation:
    conv = Conversation(
        user_id=user.id, title=title or DEFAULT_TITLE, language=user.preferred_language
    )
    session.add(conv)
    await session.commit()
    await session.refresh(conv)
    return conv


async def list_for_user(session: AsyncSession, user: User) -> Sequence[Conversation]:
    return (
        await session.scalars(
            select(Conversation)
            .where(Conversation.user_id == user.id, Conversation.archived_at.is_(None))
            .order_by(Conversation.updated_at.desc())
            .limit(100)
        )
    ).all()


async def _own_conversation(session: AsyncSession, user: User, conv_id: uuid.UUID) -> Conversation:
    conv = await session.get(Conversation, conv_id)
    if conv is None or conv.user_id != user.id:
        raise NotFoundError("Conversation not found")
    return conv


async def messages(session: AsyncSession, user: User, conv_id: uuid.UUID) -> Sequence[Message]:
    await _own_conversation(session, user, conv_id)
    return (
        await session.scalars(
            select(Message)
            .where(Message.conversation_id == conv_id)
            .order_by(Message.created_at, Message.id)
        )
    ).all()


async def post_message(
    session: AsyncSession,
    user: User,
    conv_id: uuid.UUID,
    content: str,
    runner: WorkflowRunner,
) -> PostMessageResult:
    conv = await _own_conversation(session, user, conv_id)
    latest = await session.scalar(
        select(Workflow)
        .where(Workflow.conversation_id == conv.id)
        .order_by(Workflow.created_at.desc())
        .limit(1)
    )
    if latest is not None and latest.status in IN_PROGRESS:
        raise ConflictError("Still working on your previous message", code="workflow_in_progress")

    resumed = latest is not None and latest.status is WorkflowStatus.AWAITING_CLARIFICATION
    if resumed:
        assert latest is not None
        workflow = latest
        workflow.status = WorkflowStatus.PLANNING
    else:
        workflow = Workflow(
            conversation_id=conv.id,
            user_id=user.id,
            status=WorkflowStatus.PLANNING,
            request_text=content,
        )
        session.add(workflow)
        await session.flush()
    msg = Message(
        conversation_id=conv.id, role=MessageRole.USER, content=content, workflow_id=workflow.id
    )
    session.add(msg)
    if conv.title == DEFAULT_TITLE:
        conv.title = content[:60] + ("…" if len(content) > 60 else "")
    await session.commit()
    await session.refresh(msg)

    if resumed:
        runner.resume(str(workflow.id), content)
    else:
        lang = detect_language(content, user.preferred_language.value)
        runner.start(str(workflow.id), str(user.id), lang, content)
    return PostMessageResult(
        message=MessageOut.model_validate(msg), workflow_id=workflow.id, resumed=resumed
    )


async def get_workflow(session: AsyncSession, user: User, workflow_id: uuid.UUID) -> Workflow:
    wf = await session.get(Workflow, workflow_id)
    if wf is None or (wf.user_id != user.id and user.role not in STAFF_WIDE_ROLES):
        raise NotFoundError("Workflow not found")
    return wf


async def list_workflows(session: AsyncSession, user: User, limit: int) -> Sequence[Workflow]:
    q = select(Workflow).order_by(Workflow.created_at.desc()).limit(limit)
    if user.role not in STAFF_WIDE_ROLES:
        q = q.where(Workflow.user_id == user.id)
    return (await session.scalars(q)).all()


async def workflow_detail(
    session: AsyncSession, user: User, workflow_id: uuid.UUID
) -> WorkflowDetail:
    wf = await get_workflow(session, user, workflow_id)
    tasks = (
        await session.scalars(
            select(WorkflowTask)
            .where(WorkflowTask.workflow_id == wf.id)
            .order_by(WorkflowTask.task_key)
        )
    ).all()
    calls = (
        await session.scalars(
            select(AgentExecution)
            .where(AgentExecution.workflow_id == wf.id)
            .order_by(AgentExecution.created_at)
        )
    ).all()
    approval = await session.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.workflow_id == wf.id, ApprovalRequest.status == ApprovalStatus.PENDING
        )
        .order_by(ApprovalRequest.plan_version.desc())
        .limit(1)
    )
    return WorkflowDetail(
        id=wf.id,
        conversation_id=wf.conversation_id,
        status=wf.status,
        intent=wf.intent,
        request_text=wf.request_text,
        plan_version=wf.plan_version,
        created_at=wf.created_at,
        completed_at=wf.completed_at,
        plan=wf.plan,
        plan_hash=wf.plan_hash,
        final_response=wf.final_response,
        error=wf.error,
        tasks=[TaskOut.model_validate(t) for t in tasks],
        agent_calls=[
            AgentCallOut(
                agent=c.agent,
                provider=c.provider,
                model=c.model,
                is_simulated=c.is_simulated,
                status=c.status.value,
                input_tokens=c.input_tokens,
                output_tokens=c.output_tokens,
                latency_ms=c.latency_ms,
                cost_usd=c.cost_usd,
                created_at=c.created_at,
            )
            for c in calls
        ],
        pending_approval=approval.summary if approval else None,
    )
