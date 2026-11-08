import json
import logging
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.shared.middleware import MAX_REQUEST_BODY_BYTES, RequestBodyLimitMiddleware

URL = "/api/v1/products"


@pytest.mark.parametrize("size", [MAX_REQUEST_BODY_BYTES - 1, MAX_REQUEST_BODY_BYTES])
async def test_valid_body_at_limit_reaches_endpoint(client, headers, payload, size):
    body = json.dumps(payload).encode().ljust(size, b" ")
    response = await client.post(
        URL, headers={**headers, "Content-Type": "application/json"}, content=body
    )
    assert response.status_code == 201
    assert response.json()["data"]["sku"] == payload["sku"]


async def test_maximum_unicode_fields_fit_limit(client, headers, payload):
    payload.update(sku="😀" * 64, name="😀" * 200, description="😀" * 16000)
    body = json.dumps(payload, ensure_ascii=True).encode()
    assert len(body) < MAX_REQUEST_BODY_BYTES
    response = await client.post(
        URL, headers={**headers, "Content-Type": "application/json"}, content=body
    )
    assert response.status_code == 201
    assert response.json()["data"]["description"] == payload["description"]


@pytest.mark.parametrize("declared_size", [None, "1", str(MAX_REQUEST_BODY_BYTES + 1)])
async def test_oversize_body_stops_reading_before_auth(client, declared_size):
    chunk = b"x" * 65536
    chunks_read = 0
    auth = Mock()
    # No credentials: reaching the real auth dependency would return 401 instead of 413.
    headers = {"Content-Type": "application/json"}
    if declared_size is not None:
        headers["Content-Length"] = declared_size

    async def stream():
        nonlocal chunks_read
        for _ in range(32):
            chunks_read += 1
            yield chunk

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.core.gateway_auth.hmac.compare_digest", auth)
        response = await client.post(URL, headers=headers, content=stream())
    assert response.status_code == 413
    assert response.json()["error_code"] == "REQUEST_TOO_LARGE"
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    auth.assert_not_called()
    assert chunks_read == (0 if declared_size == str(MAX_REQUEST_BODY_BYTES + 1) else 5)


async def test_one_byte_over_limit_is_rejected(client, headers):
    response = await client.post(URL, headers=headers, content=b"x" * (MAX_REQUEST_BODY_BYTES + 1))
    assert response.status_code == 413


@pytest.mark.parametrize("value", ["-1", "invalid", "1,1", "9" * 5000])
async def test_invalid_content_length_is_rejected(client, value):
    response = await client.post(URL, headers={"Content-Length": value}, content=b"{}")
    assert response.status_code == 400
    assert response.json()["error_code"] == "BAD_REQUEST"


async def test_duplicate_content_length_is_rejected(client):
    response = await client.post(
        URL, headers=[("Content-Length", "2"), ("Content-Length", "3")], content=b"{}"
    )
    assert response.status_code == 400


async def test_size_error_preserves_cors_and_access_log(settings, caplog):
    settings.cors_origins = ["https://example.test"]
    app = create_app(settings)
    with caplog.at_level(logging.INFO, logger="app.access"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                URL,
                headers={"Origin": "https://example.test", "X-Request-ID": "size-limit"},
                content=b"x" * (MAX_REQUEST_BODY_BYTES + 1),
            )
    assert response.status_code == 413
    assert response.headers["Access-Control-Allow-Origin"] == "https://example.test"
    assert response.headers["X-Request-ID"] == response.json()["request_id"] == "size-limit"
    records = [record for record in caplog.records if record.name == "app.access"]
    assert len(records) == 1 and records[0].status == 413


async def test_disconnect_during_body_does_not_call_endpoint():
    downstream = AsyncMock()
    receive = AsyncMock(
        side_effect=[
            {"type": "http.request", "body": b"partial", "more_body": True},
            {"type": "http.disconnect"},
        ]
    )
    send = AsyncMock()
    await RequestBodyLimitMiddleware(downstream)({"type": "http", "headers": []}, receive, send)
    downstream.assert_not_called()
    send.assert_not_called()


async def test_non_http_passthrough():
    downstream, receive, send = AsyncMock(), AsyncMock(), AsyncMock()
    scope = {"type": "lifespan"}
    await RequestBodyLimitMiddleware(downstream)(scope, receive, send)
    downstream.assert_awaited_once_with(scope, receive, send)


async def test_receive_after_body_is_forwarded():
    messages = []

    async def downstream(scope, receive, send):
        messages.append(await receive())
        messages.append(await receive())

    receive = AsyncMock(
        side_effect=[
            {"type": "http.request", "body": b"part-one", "more_body": True},
            {"type": "http.request", "body": b"part-two", "more_body": False},
            {"type": "http.disconnect"},
        ]
    )
    await RequestBodyLimitMiddleware(downstream)(
        {"type": "http", "headers": []}, receive, AsyncMock()
    )
    assert messages == [
        {"type": "http.request", "body": b"part-onepart-two", "more_body": False},
        {"type": "http.disconnect"},
    ]
