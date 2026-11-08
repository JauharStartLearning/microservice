from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class ErrorDetail:
    field: str
    message: str
    code: str


class AppException(Exception):
    status_code: ClassVar[int] = 500
    default_code: ClassVar[str] = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        errors: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code or self.default_code
        self.errors = errors or []


class BadRequest(AppException):
    status_code = 400
    default_code = "BAD_REQUEST"


class Unauthorized(AppException):
    status_code = 401
    default_code = "UNAUTHORIZED"


class Forbidden(AppException):
    status_code = 403
    default_code = "FORBIDDEN"


class NotFound(AppException):
    status_code = 404
    default_code = "NOT_FOUND"


class Conflict(AppException):
    status_code = 409
    default_code = "CONFLICT"


class BusinessRule(AppException):
    status_code = 422
    default_code = "BUSINESS_RULE"


class ServiceUnavailable(AppException):
    status_code = 503
    default_code = "SERVICE_UNAVAILABLE"
