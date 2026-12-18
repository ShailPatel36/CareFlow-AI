"""Tool registry: the only way an agent touches data.

Every call goes through `ToolRegistry.execute`, which enforces, in order:
  1. the agent's explicit allow-list (an agent cannot call another agent's tools),
  2. Pydantic validation of the arguments the model produced,
  3. server-side authorization of the resident the call is about (same policy as the REST API),
  4. a timeout,
  5. a read-only session: the handler's session is always rolled back, so read/prepare tools
     cannot change data even by mistake. Real changes happen only in the Phase 3 executor.
Every call, allowed or not, is recorded in `tool_executions`; denials also go to `audit_logs`.
"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import AuditDecision, ExecutionStatus, ToolExecution, User
from app.providers.base import ToolSpec
from app.schemas.agents import ToolResult
from app.security.policies import can_access_resident
from app.services.audit import record_audit

log = structlog.get_logger()


@dataclass(frozen=True)
class ToolContext:
    sessionmaker: async_sessionmaker[AsyncSession]
    user_id: uuid.UUID
    workflow_id: uuid.UUID
    agent: str
    task_key: str | None = None
    task_db_id: uuid.UUID | None = None
    timeout_seconds: float = 10.0


Handler = Callable[[AsyncSession, Any, ToolContext], Awaitable[ToolResult]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Handler
    resident_scoped: bool = True
    is_mutation: bool = False  # always False for agent tools; mutations live in the executor

    def spec(self) -> ToolSpec:
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        return ToolSpec(name=self.name, description=self.description, parameters=schema)


class ToolRegistry:
    def __init__(self, tools: list[Tool], permissions: dict[str, frozenset[str]]) -> None:
        self._tools = {t.name: t for t in tools}
        unknown = {n for names in permissions.values() for n in names} - set(self._tools)
        if unknown:
            raise ValueError(f"permissions reference unknown tools: {sorted(unknown)}")
        self._permissions = permissions

    def specs_for(self, agent: str) -> list[ToolSpec]:
        return [self._tools[n].spec() for n in sorted(self._permissions.get(agent, frozenset()))]

    def allowed(self, agent: str) -> frozenset[str]:
        return self._permissions.get(agent, frozenset())

    async def execute(self, name: str, raw_args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        started = time.perf_counter()
        tool = self._tools.get(name)
        args_json: dict[str, Any] = dict(raw_args)
        result: ToolResult

        if tool is None or name not in self.allowed(ctx.agent):
            result = ToolResult(ok=False, error=f"tool {name!r} is not permitted for {ctx.agent}")
            await self._deny(ctx, f"tool.{name}", "tool not in agent allow-list", None)
            return await self._record(ctx, name, args_json, result, started)

        try:
            args = tool.args_model.model_validate(raw_args)
            args_json = args.model_dump(mode="json")
        except ValidationError as e:
            result = ToolResult(ok=False, error=f"invalid arguments: {e.errors(include_url=False)}")
            return await self._record(ctx, name, args_json, result, started)

        async with ctx.sessionmaker() as session:
            try:
                user = await session.get(User, ctx.user_id)
                if user is None or not user.is_active:
                    result = ToolResult(ok=False, error="user is not active")
                elif tool.resident_scoped and not await can_access_resident(
                    session,
                    user,
                    getattr(args, "resident_id"),  # noqa: B009
                ):
                    result = ToolResult(ok=False, error="resident not found for this user")
                    await self._deny(
                        ctx,
                        f"tool.{name}",
                        "resident not accessible",
                        getattr(args, "resident_id"),  # noqa: B009
                    )
                else:
                    result = await asyncio.wait_for(
                        tool.handler(session, args, ctx), timeout=ctx.timeout_seconds
                    )
            except TimeoutError:
                result = ToolResult(ok=False, error=f"{name} timed out")
            except Exception as e:  # tool bugs become a failed result, not a crashed workflow
                log.exception("tool_error", tool=name)
                result = ToolResult(ok=False, error=f"{name} failed: {type(e).__name__}")
            finally:
                await session.rollback()  # read-only by construction
        return await self._record(ctx, name, args_json, result, started)

    async def _deny(
        self, ctx: ToolContext, action: str, reason: str, resident_id: uuid.UUID | None
    ) -> None:
        async with ctx.sessionmaker() as session:
            await record_audit(
                session,
                actor_user_id=ctx.user_id,
                action=action,
                entity_type="resident" if resident_id else "tool",
                entity_id=str(resident_id) if resident_id else action,
                decision=AuditDecision.DENIED,
                reason=f"{reason} (agent={ctx.agent}, workflow={ctx.workflow_id})",
                commit=True,
            )

    async def _record(
        self,
        ctx: ToolContext,
        name: str,
        args: dict[str, Any],
        result: ToolResult,
        started: float,
    ) -> ToolResult:
        async with ctx.sessionmaker() as session:
            session.add(
                ToolExecution(
                    workflow_id=ctx.workflow_id,
                    task_id=ctx.task_db_id,
                    agent=ctx.agent,
                    tool_name=name,
                    is_mutation=False,
                    args=args,
                    result=result.model_dump(mode="json"),
                    status=ExecutionStatus.SUCCEEDED if result.ok else ExecutionStatus.FAILED,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    error={"message": result.error} if result.error else None,
                )
            )
            await session.commit()
        return result
