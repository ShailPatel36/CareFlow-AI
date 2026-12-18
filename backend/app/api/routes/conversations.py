import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import CurrentUser, SessionDep
from app.orchestration.runner import WorkflowRunner
from app.schemas.conversations import (
    ConversationCreate,
    ConversationOut,
    MessageIn,
    MessageOut,
    PostMessageResult,
)
from app.services import conversations as svc

router = APIRouter(prefix="/conversations", tags=["conversations"])


def get_runner(request: Request) -> WorkflowRunner:
    runner: WorkflowRunner = request.app.state.runner
    return runner


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate, user: CurrentUser, session: SessionDep
) -> ConversationOut:
    return ConversationOut.model_validate(await svc.create(session, user, body.title))


@router.get("", response_model=list[ConversationOut])
async def list_conversations(user: CurrentUser, session: SessionDep) -> list[ConversationOut]:
    return [ConversationOut.model_validate(c) for c in await svc.list_for_user(session, user)]


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> list[MessageOut]:
    return [
        MessageOut.model_validate(m) for m in await svc.messages(session, user, conversation_id)
    ]


@router.post(
    "/{conversation_id}/messages",
    response_model=PostMessageResult,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send a message; starts a workflow (or answers a pending clarification)",
)
async def post_message(
    conversation_id: uuid.UUID,
    body: MessageIn,
    user: CurrentUser,
    session: SessionDep,
    runner: Annotated[WorkflowRunner, Depends(get_runner)],
) -> PostMessageResult:
    return await svc.post_message(session, user, conversation_id, body.content.strip(), runner)
