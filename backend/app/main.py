from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, health, residents
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.database.session import dispose_engine
from app.observability.logging import RequestContextMiddleware, configure_logging

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.environment != "development")

    app = FastAPI(
        title="CareFlow AI API",
        version="0.1.0",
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
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    register_error_handlers(app)

    app.include_router(health.router)
    for module in (auth, residents):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
