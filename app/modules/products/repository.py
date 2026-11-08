from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.modules.products.models import Product
from app.modules.products.schemas import ProductFilter
from app.shared.pagination import PageMeta
from app.shared.repository import BaseRepository


class ProductRepository(BaseRepository[Product]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Product)

    async def sku_exists(self, sku: str, *, excluding: str | None = None) -> bool:
        # A unique SKU remains reserved after soft deletion, matching the database constraint.
        query = select(Product.id).where(Product.sku == sku)
        if excluding is not None:
            query = query.where(Product.public_id != excluding)
        return await self.session.scalar(query.limit(1)) is not None

    async def list_products(self, filters: ProductFilter) -> tuple[list[Product], PageMeta]:
        conditions: list[ColumnElement[bool]] = []
        if filters.is_active is not None:
            conditions.append(Product.is_active == filters.is_active)
        if filters.min_price is not None:
            conditions.append(Product.price >= filters.min_price)
        if filters.max_price is not None:
            conditions.append(Product.price <= filters.max_price)
        if filters.q is not None:
            conditions.append(
                or_(
                    Product.name.contains(filters.q, autoescape=True),
                    Product.sku.contains(filters.q, autoescape=True),
                )
            )
        return await self.paginate(
            filters,
            sort=filters.sort,
            allowed_sort={
                "name": Product.name,
                "price": Product.price,
                "created_at": Product.created_at,
            },
            conditions=conditions,
        )
