import logging
from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.shared.exceptions import AppException, ErrorDetail
from app.shared.responses import ErrorResponse

logger = logging.getLogger(__name__)


def error_response(
    request: Request,
    status: int,
    message: str,
    error_code: str,
    errors: list[ErrorDetail] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    request_id: str = request.state.request_id
    content = ErrorResponse(
        message=message, error_code=error_code, errors=errors or [], request_id=request_id
    )
    return JSONResponse(
        content.model_dump(mode="json"),
        status_code=status,
        headers={**(headers or {}), "X-Request-ID": request_id},
    )


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    return error_response(request, exc.status_code, exc.message, exc.error_code, exc.errors)


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details = []
    for error in exc.errors():
        location = list(error["loc"])
        if location and location[0] in {"body", "query", "path", "header", "cookie"}:
            location.pop(0)
        details.append(
            ErrorDetail(
                field=".".join(str(part) for part in location),
                message=error["msg"],
                code=error["type"],
            )
        )
    return error_response(request, 422, "Request validation failed", "VALIDATION_ERROR", details)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return error_response(
        request, exc.status_code, str(exc.detail), f"HTTP_{exc.status_code}", headers=exc.headers
    )


async def integrity_exception_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    code = exc.orig.args[0] if exc.orig and exc.orig.args else None
    if code == 1062:
        return error_response(request, 409, "Entry already exists", "DUPLICATE_ENTRY")
    if code in {1451, 1452}:
        return error_response(request, 409, "Related record constraint failed", "FK_VIOLATION")
    # SQLAlchemy exceptions may contain bound values; log the code, never the query/parameters.
    logger.error("Database integrity failure", extra={"db_code": code})
    return error_response(request, 500, "Internal server error", "INTERNAL_ERROR")


async def operational_exception_handler(request: Request, exc: OperationalError) -> JSONResponse:
    logger.error("Database unavailable", extra={"error_type": type(exc.orig).__name__})
    return error_response(request, 503, "Database unavailable", "DB_UNAVAILABLE")


async def unexpected_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled exception", exc_info=(type(exc), exc, exc.__traceback__))
    return error_response(request, 500, "Internal server error", "INTERNAL_ERROR")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppException, app_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(
        RequestValidationError,
        validation_exception_handler,  # type: ignore[arg-type]
    )
    app.add_exception_handler(HTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(IntegrityError, integrity_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(
        OperationalError,
        operational_exception_handler,  # type: ignore[arg-type]
    )
    app.add_exception_handler(Exception, unexpected_exception_handler)
