import logging
import re
from time import perf_counter
from uuid import uuid7

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import consumer_id_context, request_id_context
from app.shared.handlers import error_response, unexpected_exception_handler

logger = logging.getLogger("app.access")
MAX_REQUEST_BODY_BYTES = 256 * 1024


class RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        lengths = Headers(scope=scope).getlist("Content-Length")
        try:
            if len(lengths) > 1 or (lengths and not re.fullmatch(r"[0-9]+", lengths[0])):
                raise ValueError("Invalid Content-Length")
            declared_size = int(lengths[0]) if lengths else 0
        except ValueError:
            response = error_response(Request(scope), 400, "Invalid Content-Length", "BAD_REQUEST")
            await response(scope, receive, send)
            return

        # Buffer only up to the limit, before FastAPI reads JSON or runs dependencies.
        body = bytearray()
        too_large = declared_size > MAX_REQUEST_BODY_BYTES
        while not too_large:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            too_large = len(body) + len(chunk) > MAX_REQUEST_BODY_BYTES
            if too_large:
                break
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        if too_large:
            response = error_response(
                Request(scope), 413, "Request body exceeds 256 KiB", "REQUEST_TOO_LARGE"
            )
            await response(scope, receive, send)
            return

        body_sent = False

        async def replay_body() -> Message:
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay_body, send)


class RequestIDMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        supplied = Headers(scope=scope).get("X-Request-ID", "")
        request_id = supplied if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", supplied) else str(uuid7())
        scope.setdefault("state", {})["request_id"] = request_id
        request_token = request_id_context.set(request_id)
        consumer_token = consumer_id_context.set(None)
        started_at = perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_with_id)
            except Exception as exc:
                if response_started:
                    raise
                # Catch before ServerErrorMiddleware so 500s retain context and access logging.
                response = await unexpected_exception_handler(Request(scope), exc)
                await response(scope, receive, send_with_id)
        finally:
            logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "duration_ms": round((perf_counter() - started_at) * 1000, 3),
                },
            )
            consumer_id_context.reset(consumer_token)
            request_id_context.reset(request_token)
