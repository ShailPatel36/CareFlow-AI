import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Language, MessageRole, TaskStatus, WorkflowStatus


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=200)


class ConversationOut(_ORM):
    id: uuid.UUID
    title: str
    language: Language
    created_at: datetime
    updated_at: datetime


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=2000)


class MessageOut(_ORM):
    id: uuid.UUID
    role: MessageRole
    content: str
    content_type: str
    payload: dict[str, Any] | None
    workflow_id: uuid.UUID | None
    created_at: datetime


class PostMessageResult(BaseModel):
    message: MessageOut
    workflow_id: uuid.UUID
    resumed: bool = Field(description="True when the message answered a pending clarification")


class TaskOut(_ORM):
    task_key: str
    agent: str
    description: str
    depends_on: list[str]
    status: TaskStatus
    result: dict[str, Any] | None
    error: dict[str, Any] | None


class AgentCallOut(_ORM):
    agent: str
    provider: str
    model: str
    is_simulated: bool
    status: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    cost_usd: Decimal | None
    created_at: datetime


class WorkflowSummary(_ORM):
    id: uuid.UUID
    conversation_id: uuid.UUID | None
    status: WorkflowStatus
    intent: str | None
    request_text: str
    plan_version: int
    created_at: datetime
    completed_at: datetime | None


class WorkflowDetail(WorkflowSummary):
    plan: dict[str, Any] | None
    plan_hash: str | None
    final_response: str | None
    error: dict[str, Any] | None
    tasks: list[TaskOut]
    agent_calls: list[AgentCallOut]
    pending_approval: dict[str, Any] | None
