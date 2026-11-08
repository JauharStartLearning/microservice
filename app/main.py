from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1 import router as api_router
from app.core.config import Settings
from app.core.logging import configure_logging
from app.db.session import Database
from app.shared.handlers import register_exception_handlers
from app.shared.middleware import RequestBodyLimitMiddleware, RequestIDMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    configuration = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging("DEBUG" if configuration.app_debug else configuration.log_level)
        database = Database(configuration)
        app.state.database = database
        try:
            yield
        finally:
            await database.dispose()

    # APP_DEBUG controls diagnostics, never the HTML traceback error handler.
    app = FastAPI(title=configuration.app_name, debug=False, lifespan=lifespan)
    app.state.settings = configuration
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router, prefix=configuration.api_prefix)
    app.add_middleware(RequestBodyLimitMiddleware)
    if configuration.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=configuration.cors_origins,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "apikey", "X-Request-ID"],
            expose_headers=["X-Request-ID"],
        )
    app.add_middleware(RequestIDMiddleware)
    return app
