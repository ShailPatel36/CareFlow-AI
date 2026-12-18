"""One place where agents call a model.

Handles: per-agent provider/model selection, the active versioned prompt, timeouts, bounded
retries with exponential backoff, structured-output validation, and recording every attempt in
`agent_executions` (tokens, latency, estimated cost, simulated flag; unknown stays NULL).
"""

import asyncio
import time
import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select

from app.models import AgentConfig, AgentExecution, ExecutionStatus
from app.orchestration.deps import WorkflowDeps
from app.orchestration.store import emit
from app.prompts.registry import active_prompt
from app.providers.base import ChatMessage, LLMRequest, LLMResponse, ProviderError, ToolSpec
from app.providers.registry import estimate_cost


async def call_llm(
    deps: WorkflowDeps,
    *,
    workflow_id: str,
    agent: str,
    messages: list[ChatMessage],
    prompt_agent: str | None = None,
    tools: list[ToolSpec] | None = None,
    response_schema: type[BaseModel] | None = None,
    context: dict[str, Any] | None = None,
) -> LLMResponse:
    prompt_key = prompt_agent or agent
    async with deps.sessionmaker() as s:
        cfg = await s.scalar(select(AgentConfig).where(AgentConfig.agent == agent))
        prompt_version_id, system = await active_prompt(s, prompt_key)
    if cfg is not None and not cfg.enabled:
        raise ProviderError(f"agent {agent!r} is disabled in settings", retryable=False)
    provider = deps.providers.get(
        cfg.provider if cfg else "default", cfg.model if cfg else "default"
    )
    request = LLMRequest(
        agent=prompt_key,
        system=system,
        messages=messages,
        tools=tools or [],
        response_schema=response_schema,
        max_output_tokens=cfg.max_tokens if cfg else 2048,
        temperature=float(cfg.temperature) if cfg and provider.name != "mock" else None,
        context=context or {},
    )

    attempts = max(deps.settings.llm_max_attempts, 1)
    last_error = "unknown error"
    for attempt in range(1, attempts + 1):
        started = time.perf_counter()
        try:
            resp = await asyncio.wait_for(
                provider.generate(request), timeout=deps.settings.llm_timeout_seconds
            )
            if response_schema is not None and resp.parsed is None and not resp.tool_calls:
                raise ProviderError("model returned no valid structured output")
        except (ProviderError, TimeoutError) as e:
            retryable = getattr(e, "retryable", True)
            last_error = str(e) or type(e).__name__
            await _record(
                deps,
                workflow_id,
                agent,
                prompt_version_id,
                provider.name,
                provider.model,
                None,
                started,
                last_error,
                attempt,
            )
            if not retryable or attempt == attempts:
                raise ProviderError(f"{agent}: {last_error}", retryable=False) from e
            await asyncio.sleep(0.25 * 2 ** (attempt - 1))  # 0.25s, 0.5s, ...
            continue
        await _record(
            deps,
            workflow_id,
            agent,
            prompt_version_id,
            resp.provider,
            resp.model,
            resp,
            started,
            None,
            attempt,
        )
        return resp
    raise ProviderError(f"{agent}: {last_error}", retryable=False)  # pragma: no cover


async def _record(
    deps: WorkflowDeps,
    workflow_id: str,
    agent: str,
    prompt_version_id: uuid.UUID | None,
    provider: str,
    model: str,
    resp: LLMResponse | None,
    started: float,
    error: str | None,
    attempt: int,
) -> None:
    latency = int((time.perf_counter() - started) * 1000)
    async with deps.sessionmaker() as s:
        s.add(
            AgentExecution(
                workflow_id=uuid.UUID(workflow_id),
                agent=agent,
                prompt_version_id=prompt_version_id,
                provider=provider,
                model=model,
                is_simulated=resp.simulated if resp else provider == "mock",
                input_tokens=resp.usage.input_tokens if resp else None,
                output_tokens=resp.usage.output_tokens if resp else None,
                latency_ms=latency,
                cost_usd=estimate_cost(model, resp.usage) if resp else None,
                status=ExecutionStatus.SUCCEEDED if resp else ExecutionStatus.FAILED,
                error={"message": error, "attempt": attempt} if error else None,
            )
        )
        await s.commit()
    await emit(
        deps.sessionmaker,
        workflow_id,
        "llm_call",
        agent=agent,
        provider=provider,
        model=model,
        ok=resp is not None,
        simulated=bool(resp and resp.simulated),
        latency_ms=latency,
        attempt=attempt,
        input_tokens=resp.usage.input_tokens if resp else None,
        output_tokens=resp.usage.output_tokens if resp else None,
    )
