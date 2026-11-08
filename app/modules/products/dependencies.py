from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Request

from app.core.gateway_auth import GatewayConsumer, require_consumer
from app.db.session import Database
from app.db.uow import UnitOfWork
from app.modules.products.repository import ProductRepository
from app.modules.products.service import ProductService


async def get_product_service(
    request: Request,
    consumer: Annotated[GatewayConsumer, Depends(require_consumer)],
) -> AsyncIterator[ProductService]:
    database = cast(Database, request.app.state.database)
    async with UnitOfWork(database.session_factory) as uow:
        yield ProductService(ProductRepository(uow.session), uow)
