from collections.abc import Callable

from app.providers.base import LLMRequest, LLMResponse, ProviderError


class MockProvider:
    """Deterministic, free provider for local demos and tests. Every response it produces is
    marked `simulated=True`, stored as such, and shown with a "simulated" label in the UI."""

    name = "mock"
    model = "mock-deterministic"

    def __init__(self, behaviors: dict[str, Callable[[LLMRequest], LLMResponse]]) -> None:
        self._behaviors = behaviors

    async def generate(self, request: LLMRequest) -> LLMResponse:
        behavior = self._behaviors.get(request.agent)
        if behavior is None:
            raise ProviderError(
                f"mock provider has no behaviour for agent {request.agent!r}", retryable=False
            )
        return behavior(request)
