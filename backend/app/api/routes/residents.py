import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.api.deps import CurrentUser, SessionDep
from app.core.time import agency_today
from app.schemas.residents import ResidentDetail, ResidentSchedule, ResidentSummary
from app.services import residents as resident_service

router = APIRouter(prefix="/residents", tags=["residents"])


@router.get("", response_model=list[ResidentSummary])
async def list_residents(
    user: CurrentUser,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100, description="Name search")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ResidentSummary]:
    rows = await resident_service.list_for_user(session, user, q, limit, offset)
    return [ResidentSummary.model_validate(r) for r in rows]


@router.get("/{resident_id}", response_model=ResidentDetail)
async def get_resident(
    resident_id: uuid.UUID, request: Request, user: CurrentUser, session: SessionDep
) -> ResidentDetail:
    return await resident_service.get_detail(
        session, user, resident_id, getattr(request.state, "request_id", None)
    )


@router.get("/{resident_id}/schedule", response_model=ResidentSchedule)
async def get_schedule(
    resident_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
) -> ResidentSchedule:
    start = from_date or agency_today()
    end = to_date or start + timedelta(days=6)
    return await resident_service.get_schedule(
        session, user, resident_id, start, end, getattr(request.state, "request_id", None)
    )
