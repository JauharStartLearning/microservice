import hmac
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Annotated, Any, cast

from fastapi import Depends, Request

from app.core.config import Settings
from app.core.logging import consumer_id_context
from app.shared.exceptions import Forbidden, Unauthorized


@dataclass(frozen=True, slots=True)
class GatewayConsumer:
    id: str
    username: str | None
    custom_id: str | None
    credential_id: str | None
    groups: list[str]
    is_anonymous: bool


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def read_header(request: Request, name: str, *, max_length: int = 255) -> str | None:
    values = request.headers.getlist(name)
    if len(values) > 1:
        raise Unauthorized("Ambiguous gateway identity", error_code="GATEWAY_UNTRUSTED")
    if not values:
        return None
    value = values[0].strip()
    if len(value) > max_length or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise Unauthorized("Invalid gateway identity", error_code="GATEWAY_UNTRUSTED")
    return value or None


async def get_consumer(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> GatewayConsumer | None:
    if settings.auth_dev_bypass:
        consumer = GatewayConsumer(
            id=settings.auth_dev_consumer_id,
            username="local-developer",
            custom_id=None,
            credential_id=None,
            groups=settings.auth_dev_groups.copy(),
            is_anonymous=False,
        )
    else:
        secret = settings.gateway_shared_secret
        if secret is not None:
            supplied = read_header(request, settings.gateway_header_secret, max_length=4096) or ""
            if not hmac.compare_digest(
                supplied.encode("utf-8"), secret.get_secret_value().encode("utf-8")
            ):
                raise Unauthorized("Untrusted gateway", error_code="GATEWAY_UNTRUSTED")
        consumer_id = read_header(request, settings.gateway_header_consumer_id)
        if consumer_id is None:
            return None
        anonymous = read_header(request, settings.gateway_header_anonymous)
        if anonymous is not None and anonymous.lower() not in {"true", "false"}:
            raise Unauthorized("Invalid gateway identity", error_code="GATEWAY_UNTRUSTED")
        raw_groups = read_header(request, settings.gateway_header_groups, max_length=4096) or ""
        consumer = GatewayConsumer(
            id=consumer_id,
            username=read_header(request, settings.gateway_header_username),
            custom_id=read_header(request, settings.gateway_header_custom_id),
            credential_id=read_header(request, settings.gateway_header_credential_id),
            groups=list(
                dict.fromkeys(group.strip() for group in raw_groups.split(",") if group.strip())
            ),
            is_anonymous=anonymous is not None and anonymous.lower() == "true",
        )
    request.state.consumer = consumer
    consumer_id_context.set(consumer.id)
    return consumer


async def require_consumer(
    consumer: Annotated[GatewayConsumer | None, Depends(get_consumer)],
) -> GatewayConsumer:
    if consumer is None or consumer.is_anonymous:
        raise Unauthorized("Authenticated consumer required")
    return consumer


def require_groups(*groups: str) -> Callable[..., Coroutine[Any, Any, GatewayConsumer]]:
    async def dependency(
        consumer: Annotated[GatewayConsumer, Depends(require_consumer)],
    ) -> GatewayConsumer:
        if not set(groups).issubset(consumer.groups):
            raise Forbidden("Required consumer group is missing")
        return consumer

    return dependency
