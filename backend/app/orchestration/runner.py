"""Runs workflows in the background and resumes them after interrupts.

Each workflow is a LangGraph thread (thread_id = workflow id) checkpointed in Postgres. A run
segment ends when the graph finishes or pauses at an interrupt; the runner then emits a
`stream_end` event so live SSE streams know they can close. Runs for one workflow are serialized.
"""

import asyncio
import uuid
from collections import defaultdict
from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.agents.i18n import t
from app.models import Workflow, WorkflowStatus
from app.orchestration import store
from app.orchestration.deps import WorkflowDeps
from app.orchestration.graph import build_graph, initial_state

log = structlog.get_logger()


def psycopg_url(sqlalchemy_url: str) -> str:
    return sqlalchemy_url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def open_checkpointer(
    sqlalchemy_url: str,
) -> tuple[AsyncConnectionPool[Any], AsyncPostgresSaver]:
    pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
        conninfo=psycopg_url(sqlalchemy_url),
        max_size=10,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    await pool.open()
    saver = AsyncPostgresSaver(pool)
    await saver.setup()  # creates LangGraph's own checkpoint tables if missing
    return pool, saver


class WorkflowRunner:
    def __init__(self, deps: WorkflowDeps, checkpointer: AsyncPostgresSaver) -> None:
        self.deps = deps
        self.graph = build_graph().compile(checkpointer=checkpointer)
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    @staticmethod
    def config(workflow_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": workflow_id}}

    def start(self, workflow_id: str, user_id: str, language: str, text: str) -> None:
        self._launch(workflow_id, initial_state(workflow_id, user_id, language, text))

    def resume(self, workflow_id: str, value: Any) -> None:
        self._launch(workflow_id, Command(resume=value))

    def _launch(self, workflow_id: str, inp: Any) -> None:
        task = asyncio.create_task(self._run(workflow_id, inp), name=f"workflow:{workflow_id}")
        self._tasks[workflow_id] = task
        task.add_done_callback(
            lambda _t: (
                self._tasks.pop(workflow_id, None) if self._tasks.get(workflow_id) is _t else None
            )
        )

    async def run_now(self, workflow_id: str, inp: Any) -> None:
        """Run a segment and wait for it (used by tests and scripts)."""
        await self._run(workflow_id, inp)

    async def wait(self, workflow_id: str, limit_seconds: float = 60.0) -> None:
        task = self._tasks.get(workflow_id)
        if task is not None:
            await asyncio.wait_for(asyncio.shield(task), limit_seconds)

    async def _run(self, workflow_id: str, inp: Any) -> None:
        sm = self.deps.sessionmaker
        async with self._locks[workflow_id]:
            try:
                await self.graph.ainvoke(
                    inp, self.config(workflow_id), context=self.deps, durability="sync"
                )
            except Exception as e:
                log.exception("workflow_failed", workflow_id=workflow_id)
                try:
                    snapshot = await self.graph.aget_state(self.config(workflow_id))
                    lang = str(snapshot.values.get("language", "en"))
                except Exception:
                    lang = "en"
                await store.add_message(sm, workflow_id, t("failed", lang))
                await store.set_status(
                    sm,
                    workflow_id,
                    WorkflowStatus.FAILED,
                    error={"message": f"{type(e).__name__}: {e}"[:1000]},
                )
            finally:
                async with sm() as s:
                    wf = await s.get(Workflow, uuid.UUID(workflow_id))
                    status = wf.status.value if wf else "unknown"
                await store.emit(sm, workflow_id, "stream_end", status=status)

    async def aclose(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
