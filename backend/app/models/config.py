import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk


class PromptVersion(UUIDPk, Timestamps, Base):
    """Immutable, versioned system prompt for one agent (FR-14)."""

    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("agent", "version"),)

    agent: Mapped[str] = mapped_column(String(50), index=True)
    version: Mapped[int] = mapped_column(Integer)
    system_prompt: Mapped[str] = mapped_column(Text)
    output_schema_name: Mapped[str | None] = mapped_column(String(100))
    changelog: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class AgentConfig(UUIDPk, Timestamps, Base):
    __tablename__ = "agent_configs"

    agent: Mapped[str] = mapped_column(String(50), unique=True)
    provider: Mapped[str] = mapped_column(String(50), default="mock")
    model: Mapped[str] = mapped_column(String(100), default="mock-deterministic")
    temperature: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("0"))
    max_tokens: Mapped[int] = mapped_column(Integer, default=1024)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    active_prompt_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prompt_versions.id", ondelete="SET NULL")
    )


class BusinessRuleConfig(UUIDPk, Timestamps, Base):
    """Configurable rule parameters. `is_illustrative` marks values that are demo assumptions,
    not real agency policy."""

    __tablename__ = "business_rule_configs"

    key: Mapped[str] = mapped_column(String(100), unique=True)
    value: Mapped[Any] = mapped_column(JSONB)
    description: Mapped[str] = mapped_column(String(500))
    is_illustrative: Mapped[bool] = mapped_column(Boolean, default=True)
