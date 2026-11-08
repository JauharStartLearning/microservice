from typing import Any
from uuid import uuid7

from app.db.uow import UnitOfWork
from app.modules.products.models import Product
from app.modules.products.repository import ProductRepository
from app.modules.products.schemas import ProductFilter
from app.shared.pagination import PageMeta
from app.shared.utils.datetime import utcnow


class FakeUnitOfWork(UnitOfWork):
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class FakeProductRepository(ProductRepository):
    def __init__(self) -> None:
        self.items: dict[str, Product] = {}

    async def add(self, entity: Product) -> Product:
        entity.public_id = str(uuid7())
        entity.id = len(self.items) + 1
        entity.created_at = utcnow()
        entity.updated_at = entity.created_at
        entity.deleted_at = None
        self.items[entity.public_id] = entity
        return entity

    async def get_by_public_id(self, public_id: str) -> Product | None:
        item = self.items.get(public_id)
        return item if item is not None and item.deleted_at is None else None

    async def sku_exists(self, sku: str, *, excluding: str | None = None) -> bool:
        return any(
            item.sku.casefold() == sku.casefold() and item.public_id != excluding
            for item in self.items.values()
        )

    async def update(self, entity: Product, values: dict[str, Any]) -> Product:
        for key, value in values.items():
            setattr(entity, key, value)
        entity.updated_at = utcnow()
        return entity

    async def soft_delete(self, entity: Product) -> None:
        entity.deleted_at = utcnow()

    async def list_products(self, filters: ProductFilter) -> tuple[list[Product], PageMeta]:
        items = [item for item in self.items.values() if item.deleted_at is None]
        return (
            items[filters.offset : filters.offset + filters.size],
            PageMeta.from_total(filters, len(items)),
        )
