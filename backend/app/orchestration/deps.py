from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.providers.registry import ProviderFactory
from app.tools.base import ToolRegistry


@dataclass(frozen=True)
class WorkflowDeps:
    """Runtime dependencies handed to every graph node via LangGraph's `context`.

    They are deliberately *not* part of the graph state: state is checkpointed to Postgres and
    must stay plain JSON, while these are live objects (DB pool, provider clients)."""

    sessionmaker: async_sessionmaker[AsyncSession]
    providers: ProviderFactory
    tools: ToolRegistry
    settings: Settings
