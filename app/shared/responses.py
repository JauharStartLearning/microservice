from typing import Any, Literal

from pydantic import BaseModel, Field

from app.shared.exceptions import ErrorDetail
from app.shared.pagination import PageMeta


class ApiResponse[T](BaseModel):
    success: Literal[True] = True
    message: str = "OK"
    data: T
    meta: PageMeta | None = None


class ErrorResponse(BaseModel):
    success: Literal[False] = False
    message: str
    error_code: str
    errors: list[ErrorDetail] = Field(default_factory=list)
    request_id: str


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorResponse} for status in (400, 401, 403, 404, 409, 413, 422, 500, 503)
}


def ok[T](data: T, message: str = "OK", meta: PageMeta | None = None) -> ApiResponse[T]:
    return ApiResponse(data=data, message=message, meta=meta)


def created[T](data: T, message: str = "Created") -> ApiResponse[T]:
    return ok(data, message=message)


def paginated[T](items: list[T], page_meta: PageMeta) -> ApiResponse[list[T]]:
    return ok(items, meta=page_meta)
