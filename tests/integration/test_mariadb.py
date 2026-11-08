from decimal import Decimal
from uuid import uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.uow import UnitOfWork
from app.modules.products.models import Product
from app.modules.products.repository import ProductRepository
from app.modules.products.schemas import ProductCreate, ProductFilter
from app.modules.products.service import ProductService
from app.shared.exceptions import BadRequest
from app.shared.pagination import PageParams

pytestmark = pytest.mark.integration
URL = "/api/v1/products"


async def test_full_crud_filters_sorting_and_soft_delete(api, headers, payload):
    ids = []
    for i in range(3):
        response = await api.post(
            URL,
            headers=headers,
            json={
                **payload,
                "sku": f"SKU-{i}",
                "name": f"Product {i}",
                "price": str(i + 1),
                "is_active": i != 2,
            },
        )
        assert response.status_code == 201, response.text
        data = response.json()["data"]
        assert data["created_at"].endswith("Z")
        assert data["price"] == f"{i + 1}.00"
        ids.append(data["public_id"])
    response = await api.get(
        URL,
        headers=headers,
        params={
            "is_active": "true",
            "min_price": "1",
            "max_price": "2",
            "sort": "-price",
            "q": "Product",
            "page": 1,
            "size": 1,
        },
    )
    assert response.json()["meta"] == {"page": 1, "size": 1, "total": 2, "total_pages": 2}
    assert response.json()["data"][0]["sku"] == "SKU-1"
    assert not (await api.get(URL, headers=headers, params={"q": "%"})).json()["data"]
    response = await api.patch(URL + "/" + ids[0], headers=headers, json={"description": "hello"})
    assert response.status_code == 200 and response.json()["data"]["price"] == "1.00"
    response = await api.patch(URL + "/" + ids[0], headers=headers, json={"description": None})
    assert response.json()["data"]["description"] is None
    duplicate = await api.patch(URL + "/" + ids[0], headers=headers, json={"sku": "sku-1"})
    assert duplicate.status_code == 409 and duplicate.json()["error_code"] == "SKU_ALREADY_EXISTS"
    assert (await api.delete(URL + "/" + ids[0], headers=headers)).status_code == 200
    assert (await api.get(URL + "/" + ids[0], headers=headers)).status_code == 404
    assert (await api.get(URL, headers=headers)).json()["meta"]["total"] == 2
    duplicate = await api.post(URL, headers=headers, json={**payload, "sku": "SKU-0"})
    assert duplicate.json()["error_code"] == "SKU_ALREADY_EXISTS"
    assert (await api.get("/health/ready")).status_code == 200


async def test_repository_contract_and_uncommitted_rollback(session_factory, payload):
    async with UnitOfWork(session_factory) as uow:
        repository = ProductRepository(uow.session)
        product = await repository.add(
            Product(**ProductCreate(**payload).model_dump(), created_by="a", updated_by="a")
        )
        public_id = product.public_id
        assert (await repository.get(product.id)).public_id == public_id
        assert (await repository.get_by(sku=payload["sku"])).public_id == public_id
        assert await repository.exists(sku=payload["sku"])
        items, meta = await repository.paginate(
            PageParams(),
            sort="name",
            allowed_sort={"name": Product.name},
            filters={"is_active": True},
        )
        assert len(items) == meta.total == 1
        with pytest.raises(BadRequest):
            await repository.paginate(PageParams(), sort="id", allowed_sort={"name": Product.name})
    async with UnitOfWork(session_factory) as uow:
        assert await ProductRepository(uow.session).get_by_public_id(public_id) is None


async def test_default_queries_hide_deleted_and_hard_delete(session_factory, payload):
    async with UnitOfWork(session_factory) as uow:
        repository = ProductRepository(uow.session)
        service = ProductService(repository, uow)
        result = await service.create(ProductCreate(**payload), "a")
        product = await repository.get_by_public_id(str(result.public_id))
        internal_id = product.id
        await repository.soft_delete(product)
        assert await repository.get(internal_id) is None
        assert await repository.get_by(sku=payload["sku"]) is None
        assert not await repository.exists(sku=payload["sku"])
        assert (await repository.list_products(ProductFilter()))[1].total == 0
        assert await repository.sku_exists(payload["sku"])
        await repository.hard_delete(product)
        assert not await repository.sku_exists(payload["sku"])
        await uow.commit()


async def test_real_duplicate_error_and_rollback(session_factory, payload):
    async with UnitOfWork(session_factory) as uow:
        await ProductService(ProductRepository(uow.session), uow).create(
            ProductCreate(**payload), "a"
        )
    with pytest.raises(IntegrityError) as error:
        async with UnitOfWork(session_factory) as uow:
            await ProductRepository(uow.session).add(
                Product(**ProductCreate(**payload).model_dump(), created_by="b", updated_by="b")
            )
            await uow.commit()
    assert error.value.orig.args[0] == 1062
    async with UnitOfWork(session_factory) as uow:
        product = await ProductRepository(uow.session).get_by(sku=payload["sku"])
        assert product.price == Decimal("12.50")


async def test_real_1062_handler(api, session_factory, headers, payload):
    await api.post(URL, headers=headers, json=payload)
    app = api._transport.app

    @app.get("/_real_duplicate")
    async def duplicate():
        async with UnitOfWork(session_factory) as uow:
            await ProductRepository(uow.session).add(
                Product(**ProductCreate(**payload).model_dump(), created_by="a", updated_by="a")
            )

    response = await api.get("/_real_duplicate")
    assert response.status_code == 409
    assert response.json()["error_code"] == "DUPLICATE_ENTRY"


async def test_real_foreign_key_errors(database):
    # Temporary tables cannot have foreign keys in MariaDB; unique fixture names avoid collisions.
    suffix = uuid7().hex
    parent, child = f"test_parent_{suffix}", f"test_child_{suffix}"
    async with database.engine.connect() as connection:
        try:
            await connection.execute(
                text(f"CREATE TABLE {parent} (id BIGINT PRIMARY KEY) ENGINE=InnoDB")
            )
            await connection.execute(
                text(
                    f"CREATE TABLE {child} (id BIGINT PRIMARY KEY, parent_id BIGINT, "
                    f"FOREIGN KEY (parent_id) REFERENCES {parent}(id)) ENGINE=InnoDB"
                )
            )
            with pytest.raises(IntegrityError) as missing_parent:
                await connection.execute(text(f"INSERT INTO {child} VALUES (1, 99)"))
            assert missing_parent.value.orig.args[0] == 1452
            await connection.execute(text(f"INSERT INTO {parent} VALUES (1)"))
            await connection.execute(text(f"INSERT INTO {child} VALUES (1, 1)"))
            with pytest.raises(IntegrityError) as referenced_parent:
                await connection.execute(text(f"DELETE FROM {parent} WHERE id = 1"))
            assert referenced_parent.value.orig.args[0] == 1451
        finally:
            await connection.rollback()
            await connection.execute(text(f"DROP TABLE IF EXISTS {child}"))
            await connection.execute(text(f"DROP TABLE IF EXISTS {parent}"))
            await connection.commit()
