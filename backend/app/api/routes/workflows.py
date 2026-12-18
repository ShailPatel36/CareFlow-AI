import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from sqlalchemy import select
from sse_starlette import EventSourceResponse, ServerSentEvent

from app.api.deps import CurrentUser, SessionDep
from app.models import Workflow, WorkflowEvent
from app.orchestration.store import RESTING
from app.schemas.conversations import WorkflowDetail, WorkflowSummary
from app.services import conversations as svc

router = APIRouter(prefix="/workflows", tags=["workflows"])

POLL_SECONDS = 0.35
MAX_STREAM_SECONDS = 600
BATCH = 200


@router.get("", response_model=list[WorkflowSummary])
async def list_workflows(
    user: CurrentUser, session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[WorkflowSummary]:
    return [
        WorkflowSummary.model_validate(w) for w in await svc.list_workflows(session, user, limit)
    ]


@router.get("/{workflow_id}", response_model=WorkflowDetail)
async def get_workflow(
    workflow_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> WorkflowDetail:
    return await svc.workflow_detail(session, user, workflow_id)


@router.get(
    "/{workflow_id}/events",
    summary="Server-Sent Events stream of workflow progress (resumable with Last-Event-ID)",
)
async def stream_events(
    workflow_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    after: Annotated[int | None, Query(ge=0)] = None,
    last_event_id: Annotated[str | None, Header()] = None,
) -> EventSourceResponse:
    await svc.get_workflow(session, user, workflow_id)  # authorizes (404 if not allowed)
    start = int(last_event_id) if last_event_id and last_event_id.isdigit() else (after or 0)
    sessionmaker = request.app.state.deps.sessionmaker

    async def events() -> AsyncIterator[ServerSentEvent]:
        last = start
        deadline = time.monotonic() + MAX_STREAM_SECONDS
        while time.monotonic() < deadline and not await request.is_disconnected():
            async with sessionmaker() as s:
                rows = (
                    await s.scalars(
                        select(WorkflowEvent)
                        .where(WorkflowEvent.workflow_id == workflow_id, WorkflowEvent.id > last)
                        .order_by(WorkflowEvent.id)
                        .limit(BATCH)
                    )
                ).all()
                wf_status = await s.scalar(
                    select(Workflow.status).where(Workflow.id == workflow_id)
                )
                latest_type = await s.scalar(
                    select(WorkflowEvent.event_type)
                    .where(WorkflowEvent.workflow_id == workflow_id)
                    .order_by(WorkflowEvent.id.desc())
                    .limit(1)
                )
            for ev in rows:
                last = ev.id
                yield ServerSentEvent(
                    id=str(ev.id),
                    event=ev.event_type,
                    data=json.dumps(
                        {
                            "type": ev.event_type,
                            "created_at": ev.created_at.isoformat(),
                            **ev.payload,
                        },
                        default=str,
                    ),
                )
            # Close once the run segment has ended and everything has been delivered.
            caught_up = len(rows) < BATCH
            if caught_up and latest_type == "stream_end" and wf_status in RESTING:
                return
            await asyncio.sleep(POLL_SECONDS)

    return EventSourceResponse(events(), ping=15)
