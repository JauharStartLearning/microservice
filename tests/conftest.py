import os

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app
from app.modules.products.dependencies import get_product_service
from app.modules.products.service import ProductService
from tests.fakes import FakeProductRepository, FakeUnitOfWork


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch):
    for name in list(os.environ):
        if name.lower() in Settings.model_fields:
            monkeypatch.delenv(name)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, gateway_shared_secret="test-gateway-secret")


@pytest.fixture
def repository() -> FakeProductRepository:
    return FakeProductRepository()


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def service(repository, uow) -> ProductService:
    return ProductService(repository, uow)


@pytest.fixture
def application(settings, service) -> FastAPI:
    app = create_app(settings)

    async def fake_service():
        yield service

    app.dependency_overrides[get_product_service] = fake_service
    return app


@pytest.fixture
async def client(application):
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as ac:
        yield ac


@pytest.fixture
def headers() -> dict[str, str]:
    return {
        "X-Gateway-Secret": "test-gateway-secret",
        "X-Consumer-ID": "test-consumer",
        "X-Consumer-Groups": "products:read, products:write",
    }


@pytest.fixture
def payload() -> dict[str, object]:
    return {"sku": "P-001", "name": "Example", "price": "12.50", "stock": 3}
