from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request

from verity.api.deps import Config, RedisClient, client_address
from verity.api.errors import install_error_handlers
from verity.api.middleware import RequestMiddleware
from verity.api.routes import (
    assistant,
    auth,
    collections,
    documents,
    health,
    insights,
    organisations,
)
from verity.config import get_settings
from verity.logs import configure_logging
from verity.services.rate_limit import check_rate_limit


def _limit_requests(request: Request, redis: RedisClient, settings: Config) -> None:
    check_rate_limit(
        redis, "requests", client_address(request), settings.rate_limit_requests_per_minute, 60
    )


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    if get_settings().job_runner == "thread":
        from verity.jobs import tasks  # noqa: F401 - registers the tasks
        from verity.jobs.periodic import start_periodic_tasks

        start_periodic_tasks()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, json_output=settings.log_json)
    show_docs = settings.environment != "production"
    app = FastAPI(
        title="Verity AI API",
        version="1.0.0",
        lifespan=_lifespan,
        docs_url="/api/docs" if show_docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if show_docs else None,
    )
    app.add_middleware(
        RequestMiddleware,
        public_origin=settings.public_origin,
        # Room for the multipart envelope. The exact file limit is checked during the upload.
        max_body_bytes=settings.max_upload_bytes + 1024 * 1024,
        proxy_secret=(settings.proxy_secret.get_secret_value() if settings.proxy_secret else None),
    )
    install_error_handlers(app)

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(_limit_requests)])
    for module in (auth, organisations, collections, documents, assistant, insights):
        api.include_router(module.router)
    app.include_router(api)
    app.include_router(health.router, prefix="/api")
    return app


app = create_app()
