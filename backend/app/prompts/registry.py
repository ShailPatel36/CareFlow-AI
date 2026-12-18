"""Versioned system prompts (FR-14).

Prompt files live next to this module (`<agent>.md` with a small front-matter header). The seed
copies each version into `prompt_versions` (immutable rows) and points `agent_configs` at it. At
runtime the active version comes from the database, so a prompt can be changed without touching
orchestration code, and every LLM call records which prompt version produced it.
"""

import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentConfig, PromptVersion

PROMPT_DIR = Path(__file__).parent
_NS = uuid.UUID("6f1b6b0e-1c1e-4f4e-9a59-ca4ef10a0002")


@dataclass(frozen=True)
class PromptFile:
    agent: str
    version: int
    text: str
    output_schema: str | None
    changelog: str | None


def _parse(path: Path) -> PromptFile:
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---"):
        raise ValueError(f"{path.name}: missing front matter")
    _, header, body = raw.split("---", 2)
    meta = dict(line.split(":", 1) for line in header.strip().splitlines() if ":" in line)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    return PromptFile(
        agent=meta["agent"],
        version=int(meta["version"]),
        text=body.strip(),
        output_schema=meta.get("output_schema"),
        changelog=meta.get("changelog"),
    )


@lru_cache
def prompt_files() -> dict[str, PromptFile]:
    return {p.agent: p for p in (_parse(f) for f in sorted(PROMPT_DIR.glob("*.md")))}


def prompt_id(agent: str, version: int) -> uuid.UUID:
    return uuid.uuid5(_NS, f"{agent}/{version}")


async def seed_prompts(session: AsyncSession) -> int:
    inserted = 0
    for p in prompt_files().values():
        res = await session.execute(
            insert(PromptVersion)
            .values(
                id=prompt_id(p.agent, p.version),
                agent=p.agent,
                version=p.version,
                system_prompt=p.text,
                output_schema_name=p.output_schema,
                changelog=p.changelog,
            )
            .on_conflict_do_nothing()
        )
        inserted += int(getattr(res, "rowcount", 0) or 0)
        await session.execute(
            update(AgentConfig)
            .where(AgentConfig.agent == p.agent, AgentConfig.active_prompt_version_id.is_(None))
            .values(active_prompt_version_id=prompt_id(p.agent, p.version))
        )
    return inserted


async def active_prompt(session: AsyncSession, agent: str) -> tuple[uuid.UUID | None, str]:
    """(prompt_version_id, text) for the agent's active prompt; falls back to the file."""
    row = await session.scalar(
        select(PromptVersion)
        .join(AgentConfig, AgentConfig.active_prompt_version_id == PromptVersion.id)
        .where(AgentConfig.agent == agent)
    )
    if row is not None:
        return row.id, row.system_prompt
    f = prompt_files()[agent]
    found = await session.get(PromptVersion, prompt_id(agent, f.version))
    return (found.id if found else None), f.text
