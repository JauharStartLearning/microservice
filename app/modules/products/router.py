from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.gateway_auth import GatewayConsumer, require_consumer, require_groups
from app.modules.products.dependencies import get_product_service
from app.modules.products.schemas import ProductCreate, ProductFilter, ProductOut, ProductUpdate
from app.modules.products.service import ProductService
from app.shared.responses import ERROR_RESPONSES, ApiResponse, created, ok, paginated

router = APIRouter(prefix="/products", tags=["products"], responses=ERROR_RESPONSES)
type Service = Annotated[ProductService, Depends(get_product_service)]
type Reader = Annotated[GatewayConsumer, Depends(require_consumer)]
type Writer = Annotated[GatewayConsumer, Depends(require_groups("products:write"))]


@router.post("", response_model=ApiResponse[ProductOut], status_code=201)
@router.post("/", response_model=ApiResponse[ProductOut], status_code=201, include_in_schema=False)
async def create_product(
    payload: ProductCreate, consumer: Writer, service: Service
) -> ApiResponse[ProductOut]:
    return created(await service.create(payload, consumer.id), "Product created")


@router.get("", response_model=ApiResponse[list[ProductOut]])
@router.get("/", response_model=ApiResponse[list[ProductOut]], include_in_schema=False)
async def list_products(
    filters: Annotated[ProductFilter, Query()], consumer: Reader, service: Service
) -> ApiResponse[list[ProductOut]]:
    items, meta = await service.list(filters)
    return paginated(items, meta)


@router.get("/{public_id}", response_model=ApiResponse[ProductOut])
async def get_product(
    public_id: UUID, consumer: Reader, service: Service
) -> ApiResponse[ProductOut]:
    return ok(await service.get(str(public_id)))


@router.patch("/{public_id}", response_model=ApiResponse[ProductOut])
async def update_product(
    public_id: UUID, payload: ProductUpdate, consumer: Writer, service: Service
) -> ApiResponse[ProductOut]:
    return ok(await service.update(str(public_id), payload, consumer.id), "Product updated")


@router.delete("/{public_id}", response_model=ApiResponse[None])
async def delete_product(public_id: UUID, consumer: Writer, service: Service) -> ApiResponse[None]:
    await service.delete(str(public_id), consumer.id)
    return ok(None, "Product deleted")
