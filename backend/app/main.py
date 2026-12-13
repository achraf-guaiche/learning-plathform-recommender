import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.config import get_settings
from app.dependencies import check_origin
from app.errors import install_error_handlers
from app.logs import configure_logging
from app.metrics import register_queue_collector
from app.middleware import RequestLogMiddleware
from app.routers import (
    admin,
    auth,
    catalog,
    events,
    files,
    health,
    history,
    metrics,
    recommendations,
)
from app.storage import ensure_bucket

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        await asyncio.to_thread(ensure_bucket)
    except Exception as exc:  # start anyway: the readiness check reports it
        logger.warning("storage bucket not ready", extra={"error": type(exc).__name__})
    yield


def create_app() -> FastAPI:
    configure_logging(get_settings().log_level)
    app = FastAPI(
        title="Learning platform recommender",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(RequestLogMiddleware)
    install_error_handlers(app)
    for router in (
        admin.router,
        auth.router,
        catalog.router,
        events.router,
        files.router,
        health.router,
        history.router,
        recommendations.router,
    ):
        app.include_router(router, prefix="/api/v1", dependencies=[Depends(check_origin)])
    app.include_router(metrics.router)
    register_queue_collector()
    return app


app = create_app()
