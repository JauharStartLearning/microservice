import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects.mysql import dialect
from sqlalchemy.exc import OperationalError

from app.api.dependencies import get_health_service
from app.core.logging import JSONFormatter, consumer_id_context, request_id_context
from app.db.base import UTCDateTime
from app.db.uow import UnitOfWork
from app.main import create_app
from app.shared.exceptions import ServiceUnavailable
from app.shared.health import HealthService
from app.shared.middleware import RequestIDMiddleware


@pytest.mark.parametrize("commit", [True, False])
async def test_uow_never_commits_implicitly(commit):
    session = AsyncMock()
    factory = MagicMock(return_value=session)
    async with UnitOfWork(factory) as uow:
        if commit:
            await uow.commit()
    assert session.commit.await_count == int(commit)
    session.rollback.assert_awaited_once()
    session.close.assert_awaited_once()


async def test_uow_rolls_back_and_closes_on_exception():
    session = AsyncMock()
    with pytest.raises(RuntimeError):
        async with UnitOfWork(MagicMock(return_value=session)):
            raise RuntimeError("business failure")
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()
    session.close.assert_awaited_once()


async def test_uow_closes_after_rollback_failure():
    session = AsyncMock()
    session.rollback.side_effect = RuntimeError("rollback failure")
    with pytest.raises(RuntimeError):
        async with UnitOfWork(MagicMock(return_value=session)):
            pass
    session.close.assert_awaited_once()


def test_utc_datetime_round_trip():
    column = UTCDateTime()
    value = datetime(2026, 1, 1, 7, tzinfo=timezone(timedelta(hours=7)))
    stored = column.process_bind_param(value, dialect())
    assert stored == datetime(2026, 1, 1)
    restored = column.process_result_value(stored, dialect())
    assert restored == value and restored.tzinfo == UTC
    assert column.process_bind_param(None, dialect()) is None
    assert column.process_result_value(None, dialect()) is None
    with pytest.raises(ValueError, match="timezone-aware"):
        column.process_bind_param(datetime(2026, 1, 1), dialect())


async def test_lifespan_disposes_engine_even_on_failure(monkeypatch, settings):
    database = MagicMock()
    database.dispose = AsyncMock()
    monkeypatch.setattr("app.main.Database", lambda config: database)
    app = create_app(settings)
    with pytest.raises(RuntimeError):
        async with app.router.lifespan_context(app):
            assert app.state.database is database
            raise RuntimeError("stop")
    database.dispose.assert_awaited_once()


@pytest.mark.parametrize(
    "error", [TimeoutError(), OSError(), OperationalError("", {}, Exception())]
)
async def test_readiness_failures(error):
    repository = MagicMock()
    repository.ping = AsyncMock(side_effect=error)
    with pytest.raises(ServiceUnavailable) as unavailable:
        await HealthService(repository).check(0.1)
    assert unavailable.value.error_code == "DB_UNAVAILABLE"


async def test_readiness_timeout():
    async def slow_ping():
        await asyncio.sleep(1)

    repository = MagicMock()
    repository.ping = slow_ping
    with pytest.raises(ServiceUnavailable):
        await HealthService(repository).check(0.001)


async def test_health_api_success_and_failure(client, application):
    service = MagicMock()
    service.check = AsyncMock()
    application.dependency_overrides[get_health_service] = lambda: service
    assert (await client.get("/health/ready")).json()["data"]["status"] == "ready"
    service.check.side_effect = ServiceUnavailable(
        "Database unavailable", error_code="DB_UNAVAILABLE"
    )
    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["error_code"] == "DB_UNAVAILABLE"
    assert (await client.get("/health/live")).status_code == 200


async def test_request_ids_and_log_isolation(client, headers, caplog):
    with caplog.at_level(logging.INFO, logger="app.access"):
        responses = await asyncio.gather(
            client.get("/api/v1/products", headers={**headers, "X-Request-ID": "first"}),
            client.get("/health/live", headers={"X-Request-ID": "second"}),
        )
    assert [r.headers["X-Request-ID"] for r in responses] == ["first", "second"]
    assert request_id_context.get() is None and consumer_id_context.get() is None
    records = [r for r in caplog.records if r.name == "app.access"]
    assert len(records) == 2
    assert all(r.status == 200 and r.duration_ms >= 0 for r in records)


async def test_invalid_request_id_is_replaced(client):
    response = await client.get("/health/live", headers={"X-Request-ID": "invalid " * 100})
    assert len(response.headers["X-Request-ID"]) == 36


async def test_non_http_middleware_passthrough():
    downstream = AsyncMock()
    receive = AsyncMock()
    send = AsyncMock()
    scope = {"type": "lifespan"}
    await RequestIDMiddleware(downstream)(scope, receive, send)
    downstream.assert_awaited_once_with(scope, receive, send)


def test_json_formatter_binds_context_and_errors():
    record = logging.LogRecord("test", logging.INFO, "file", 1, "message", (), None)
    record.duration_ms = 2.5
    rid = request_id_context.set("request-1")
    cid = consumer_id_context.set("consumer-1")
    try:
        data = json.loads(JSONFormatter().format(record))
        assert data["request_id"] == "request-1"
        assert data["consumer_id"] == "consumer-1"
        assert data["duration_ms"] == 2.5
        assert data["level"] == "INFO"
    finally:
        request_id_context.reset(rid)
        consumer_id_context.reset(cid)


async def test_cors_disabled_by_default_and_preflight_has_id(settings):
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert "access-control-allow-origin" not in (await client.get("/health/live")).headers
    settings.cors_origins = ["https://example.test"]
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.options(
            "/api/v1/products",
            headers={"Origin": "https://example.test", "Access-Control-Request-Method": "POST"},
        )
    assert response.headers["Access-Control-Allow-Origin"] == "https://example.test"
    assert "X-Request-ID" in response.headers
