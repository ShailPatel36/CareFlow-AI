"""Chooses the provider for each agent from its `agent_configs` row and the environment."""

from decimal import Decimal

from app.core.config import Settings
from app.providers.base import LLMProvider, ProviderError, Usage
from app.providers.mock import MockProvider

# USD per 1M tokens (input, output). Paid-tier list prices for estimates only: the Gemini free
# tier costs nothing, and the true tier isn't visible to us. gemini-3.8-flash rates double on
# 2027-01-01 per Google's pricing page. Unknown models give an unknown (None) cost, never 0.
PRICES_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "gemini-3.8-flash": (Decimal("0.75"), Decimal("3.75")),
    "mock-deterministic": (Decimal("0"), Decimal("0")),
}


def estimate_cost(model: str, usage: Usage) -> Decimal | None:
    price = PRICES_PER_MTOK.get(model)
    if price is None or usage.input_tokens is None or usage.output_tokens is None:
        return None
    return (price[0] * usage.input_tokens + price[1] * usage.output_tokens) / Decimal(1_000_000)


class ProviderFactory:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._cache: dict[tuple[str, str], LLMProvider] = {}

    def resolve(self, provider: str, model: str) -> tuple[str, str]:
        name = self._settings.llm_provider if provider in ("", "default") else provider
        if model in ("", "default"):
            model = self._settings.gemini_model if name == "gemini" else "mock-deterministic"
        return name, model

    def get(self, provider: str = "default", model: str = "default") -> LLMProvider:
        name, model = self.resolve(provider, model)
        key = (name, model)
        if key not in self._cache:
            self._cache[key] = self._build(name, model)
        return self._cache[key]

    def _build(self, name: str, model: str) -> LLMProvider:
        if name == "mock":
            from app.agents.mock_behaviors import BEHAVIORS

            return MockProvider(BEHAVIORS)
        if name == "gemini":
            key = self._settings.google_api_key
            if key is None or not key.get_secret_value():
                raise ProviderError(
                    "LLM_PROVIDER=gemini but GOOGLE_API_KEY is not set", retryable=False
                )
            from app.providers.gemini import GeminiProvider

            return GeminiProvider(api_key=key.get_secret_value(), model=model)
        raise ProviderError(f"unknown provider {name!r}", retryable=False)
