from uuid import uuid7

import pytest

from app.modules.products.schemas import ProductCreate, ProductFilter, ProductUpdate
from app.shared.exceptions import BusinessRule, Conflict, NotFound


async def test_create_get_list_update_delete(service, uow, payload):
    created = await service.create(ProductCreate(**payload), "creator")
    assert created.public_id.version == 7
    assert created.created_by == created.updated_by == "creator"
    assert created.model_dump(mode="json")["price"] == "12.50"
    assert "id" not in created.model_dump()
    assert (await service.get(str(created.public_id))).sku == "P-001"
    items, meta = await service.list(ProductFilter())
    assert len(items) == meta.total == meta.total_pages == 1
    updated = await service.update(
        str(created.public_id), ProductUpdate(name="Renamed", description=None), "editor"
    )
    assert updated.name == "Renamed"
    assert updated.sku == created.sku
    assert updated.price == created.price
    assert updated.created_by == "creator" and updated.updated_by == "editor"
    await service.delete(str(created.public_id), "deleter")
    assert uow.commits == 3
    with pytest.raises(NotFound, match="Product not found"):
        await service.get(str(created.public_id))


async def test_duplicate_sku_create_and_update(service, uow, payload):
    first = await service.create(ProductCreate(**payload), "a")
    with pytest.raises(Conflict) as conflict:
        await service.create(ProductCreate(**payload), "b")
    assert conflict.value.error_code == "SKU_ALREADY_EXISTS"
    second = await service.create(ProductCreate(**{**payload, "sku": "P-002"}), "a")
    with pytest.raises(Conflict):
        await service.update(str(second.public_id), ProductUpdate(sku="p-001"), "b")
    updated = await service.update(str(first.public_id), ProductUpdate(sku="P-001"), "b")
    assert updated.sku == "P-001"
    assert uow.commits == 3


async def test_deleted_sku_remains_reserved(service, payload):
    created = await service.create(ProductCreate(**payload), "a")
    await service.delete(str(created.public_id), "a")
    with pytest.raises(Conflict):
        await service.create(ProductCreate(**payload), "a")


async def test_empty_update_business_rule(service, uow, payload):
    created = await service.create(ProductCreate(**payload), "a")
    with pytest.raises(BusinessRule) as error:
        await service.update(str(created.public_id), ProductUpdate(), "a")
    assert error.value.error_code == "EMPTY_UPDATE"
    assert uow.commits == 1


@pytest.mark.parametrize("operation", ["get", "update", "delete"])
async def test_not_found(service, uow, operation):
    args = [str(uuid7())]
    if operation == "update":
        args.extend([ProductUpdate(name="Other"), "a"])
    elif operation == "delete":
        args.append("a")
    with pytest.raises(NotFound) as error:
        await getattr(service, operation)(*args)
    assert error.value.error_code == "PRODUCT_NOT_FOUND"
    assert uow.commits == 0
