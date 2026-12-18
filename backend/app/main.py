from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, conversations, health, residents, workflows
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.database.session import dispose_engine, get_sessionmaker
from app.observability.logging import RequestContextMiddleware, configure_logging
from app.orchestration.deps import WorkflowDeps
from app.orchestration.runner import WorkflowRunner, open_checkpointer
from app.providers.registry import ProviderFactory
from app.tools import build_registry

API_PREFIX = "/api/v1"


def build_deps() -> WorkflowDeps:
    settings = get_settings()
    return WorkflowDeps(
        sessionmaker=get_sessionmaker(),
        providers=ProviderFactory(settings),
        tools=build_registry(),
        settings=settings,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    deps = build_deps()
    pool, checkpointer = await open_checkpointer(deps.settings.database_url)
    app.state.deps = deps
    app.state.runner = WorkflowRunner(deps, checkpointer)
    try:
        yield
    finally:
        await app.state.runner.aclose()
        await pool.close()
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.environment != "development")

    app = FastAPI(
        title="CareFlow AI API",
        version="0.2.0",
        description=(
            "Multi-agent home care orchestration (portfolio prototype). "
            "**All data is synthetic.** No clinical advice or real notifications."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Last-Event-ID"],
        expose_headers=["X-Request-ID"],
    )
    register_error_handlers(app)

    app.include_router(health.router)
    for module in (auth, residents, conversations, workflows):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
