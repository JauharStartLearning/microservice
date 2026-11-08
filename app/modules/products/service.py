from app.db.uow import UnitOfWork
from app.modules.products.models import Product
from app.modules.products.repository import ProductRepository
from app.modules.products.schemas import ProductCreate, ProductFilter, ProductOut, ProductUpdate
from app.shared.exceptions import BusinessRule, Conflict, NotFound
from app.shared.pagination import PageMeta


class ProductService:
    def __init__(self, repository: ProductRepository, uow: UnitOfWork) -> None:
        self.repository = repository
        self.uow = uow

    async def _find(self, public_id: str) -> Product:
        product = await self.repository.get_by_public_id(public_id)
        if product is None:
            raise NotFound("Product not found", error_code="PRODUCT_NOT_FOUND")
        return product

    async def create(self, payload: ProductCreate, consumer_id: str) -> ProductOut:
        if await self.repository.sku_exists(payload.sku):
            raise Conflict("SKU already exists", error_code="SKU_ALREADY_EXISTS")
        product = Product(**payload.model_dump(), created_by=consumer_id, updated_by=consumer_id)
        await self.repository.add(product)
        result = ProductOut.model_validate(product)
        await self.uow.commit()
        return result

    async def get(self, public_id: str) -> ProductOut:
        return ProductOut.model_validate(await self._find(public_id))

    async def list(self, filters: ProductFilter) -> tuple[list[ProductOut], PageMeta]:
        products, meta = await self.repository.list_products(filters)
        return [ProductOut.model_validate(product) for product in products], meta

    async def update(self, public_id: str, payload: ProductUpdate, consumer_id: str) -> ProductOut:
        product = await self._find(public_id)
        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise BusinessRule("Provide at least one field to update", error_code="EMPTY_UPDATE")
        sku = payload.sku
        if sku is not None and await self.repository.sku_exists(sku, excluding=public_id):
            raise Conflict("SKU already exists", error_code="SKU_ALREADY_EXISTS")
        values["updated_by"] = consumer_id
        await self.repository.update(product, values)
        result = ProductOut.model_validate(product)
        await self.uow.commit()
        return result

    async def delete(self, public_id: str, consumer_id: str) -> None:
        product = await self._find(public_id)
        await self.repository.update(product, {"updated_by": consumer_id})
        await self.repository.soft_delete(product)
        await self.uow.commit()
