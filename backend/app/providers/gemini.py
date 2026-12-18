"""Google Gemini adapter (google-genai SDK, async `generate_content`).

* Tools are passed as function declarations; automatic function calling is DISABLED, so the
  model can only *request* a tool. Our agent loop validates, authorizes and runs it.
* Structured output uses `response_mime_type="application/json"` + `response_json_schema`, and the
  JSON is still validated with Pydantic before use.
* The model's own Content objects are replayed verbatim on the next turn so Gemini's thought
  signatures survive multi-step tool use.
"""

import json
import uuid
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.providers.base import (
    ChatMessage,
    LLMRequest,
    LLMResponse,
    ProviderError,
    ToolCall,
    Usage,
)


def _to_contents(messages: list[ChatMessage]) -> list[types.Content]:
    contents: list[types.Content] = []
    pending_results: list[types.Part] = []

    def flush() -> None:
        if pending_results:
            contents.append(types.Content(role="user", parts=list(pending_results)))
            pending_results.clear()

    for m in messages:
        if m.role == "tool":
            # All results of one model turn go back together in a single user Content.
            pending_results.append(
                types.Part.from_function_response(
                    name=m.tool_name or "",
                    response={"result": m.tool_result or {}},
                    id=m.tool_call_id,
                )
            )
            continue
        flush()
        if m.role == "assistant":
            if isinstance(m.raw, types.Content):
                contents.append(m.raw)
                continue
            parts: list[types.Part] = []
            if m.content:
                parts.append(types.Part(text=m.content))
            parts += [
                types.Part(function_call=types.FunctionCall(id=c.id, name=c.name, args=c.args))
                for c in m.tool_calls
            ]
            contents.append(types.Content(role="model", parts=parts))
        else:
            contents.append(types.Content(role="user", parts=[types.Part(text=m.content or "")]))
    flush()
    return contents


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, client: Any = None) -> None:
        self.model = model
        self._client = client or genai.Client(api_key=api_key)

    def _config(self, req: LLMRequest) -> types.GenerateContentConfig:
        cfg: dict[str, Any] = {
            "system_instruction": req.system,
            "max_output_tokens": req.max_output_tokens,
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if req.temperature is not None:
            cfg["temperature"] = req.temperature
        if req.tools:
            cfg["tools"] = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=t.name,
                            description=t.description,
                            parameters_json_schema=t.parameters,
                        )
                        for t in req.tools
                    ]
                )
            ]
        if req.response_schema is not None:
            cfg["response_mime_type"] = "application/json"
            cfg["response_json_schema"] = req.response_schema.model_json_schema()
        return types.GenerateContentConfig(**cfg)

    async def generate(self, request: LLMRequest) -> LLMResponse:
        try:
            resp = await self._client.aio.models.generate_content(
                model=self.model,
                contents=_to_contents(request.messages),
                config=self._config(request),
            )
        except genai_errors.ClientError as e:  # 4xx: bad request, auth, quota
            retryable = getattr(e, "code", None) == 429
            raise ProviderError(f"Gemini rejected the request: {e}", retryable=retryable) from e
        except genai_errors.APIError as e:  # 5xx and other API failures
            raise ProviderError(f"Gemini API error: {e}") from e

        candidate = (resp.candidates or [None])[0]
        content = getattr(candidate, "content", None)
        parts = list(getattr(content, "parts", None) or [])
        if not parts:
            reason = getattr(candidate, "finish_reason", None)
            raise ProviderError(f"Gemini returned no content (finish_reason={reason})")

        tool_calls = [
            ToolCall(
                id=fc.id or f"call_{uuid.uuid4().hex[:12]}",
                name=fc.name or "",
                args=dict(fc.args or {}),
            )
            for fc in (resp.function_calls or [])
        ]
        text = (
            "".join(
                p.text
                for p in parts
                if getattr(p, "text", None) and not getattr(p, "thought", False)
            )
            or None
        )

        parsed = None
        if request.response_schema is not None and not tool_calls:
            try:
                parsed = request.response_schema.model_validate(json.loads(text or ""))
            except (json.JSONDecodeError, ValidationError) as e:
                raise ProviderError(f"Structured output failed validation: {e}") from e

        meta = resp.usage_metadata
        out_tokens = None
        if meta is not None and meta.candidates_token_count is not None:
            out_tokens = meta.candidates_token_count + (meta.thoughts_token_count or 0)
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            parsed=parsed,
            usage=Usage(
                input_tokens=meta.prompt_token_count if meta else None,
                output_tokens=out_tokens,
            ),
            provider=self.name,
            model=resp.model_version or self.model,
            simulated=False,
            raw_message=content,
        )
