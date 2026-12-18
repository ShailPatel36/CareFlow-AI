"""Provider-neutral LLM interface. Agents only ever talk to `LLMProvider`; swapping Gemini for
another vendor (or the mock) never touches orchestration code."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema of the arguments


class ToolCall(BaseModel):
    id: str
    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class ChatMessage(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    role: Literal["user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    # role == "tool"
    tool_call_id: str | None = None
    tool_name: str | None = None
    tool_result: dict[str, Any] | None = None
    # Provider-native message, replayed verbatim on the next turn (e.g. Gemini thought
    # signatures). In-memory only: never persisted or sent to another provider.
    raw: Any = Field(default=None, exclude=True)


class Usage(BaseModel):
    """Token counts. None means *unknown* (e.g. simulated output), which is not the same as 0."""

    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMRequest(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    agent: str
    system: str
    messages: list[ChatMessage]
    tools: list[ToolSpec] = Field(default_factory=list)
    response_schema: type[BaseModel] | None = None
    max_output_tokens: int = 2048
    temperature: float | None = None
    # Structured facts the mock provider uses to behave deterministically. Real providers ignore
    # this: everything they need is in `system` and `messages`.
    context: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    text: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    parsed: BaseModel | None = None
    usage: Usage = Field(default_factory=Usage)
    provider: str
    model: str
    simulated: bool = False
    raw_message: Any = Field(default=None, exclude=True)


class ProviderError(Exception):
    """A provider call failed. `retryable` tells the caller whether a bounded retry may help."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class LLMProvider(Protocol):
    name: str
    model: str

    async def generate(self, request: LLMRequest) -> LLMResponse: ...
