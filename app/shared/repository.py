from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Select, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from app.db.base import Base
from app.shared.pagination import PageMeta, PageParams, sort_expression
from app.shared.utils.datetime import utcnow

type Filters = dict[str, Any]


class HealthRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))


class BaseRepository[T: Base]:
    def __init__(self, session: AsyncSession, model: type[T]) -> None:
        self.session = session
        self.model = model

    def select_active(self) -> Select[tuple[T]]:
        return select(self.model).where(self.model.deleted_at.is_(None))

    async def get(self, internal_id: int) -> T | None:
        result = await self.session.scalars(
            self.select_active().where(self.model.id == internal_id)
        )
        return result.first()

    async def get_by_public_id(self, public_id: str) -> T | None:
        result = await self.session.scalars(
            self.select_active().where(self.model.public_id == public_id)
        )
        return result.first()

    async def get_by(self, **filters: Any) -> T | None:
        result = await self.session.scalars(self.select_active().filter_by(**filters))
        return result.first()

    async def exists(self, **filters: Any) -> bool:
        query = self.select_active().filter_by(**filters).exists()
        return bool(await self.session.scalar(select(query)))

    async def paginate(
        self,
        params: PageParams,
        *,
        sort: str,
        allowed_sort: Mapping[str, InstrumentedAttribute[Any]],
        filters: Filters | None = None,
        conditions: Sequence[ColumnElement[bool]] = (),
    ) -> tuple[list[T], PageMeta]:
        query = self.select_active().filter_by(**(filters or {})).where(*conditions)
        ordering = sort_expression(sort, allowed_sort)
        total = await self.session.scalar(select(func.count()).select_from(query.subquery()))
        result = await self.session.scalars(
            query.order_by(ordering, self.model.id.asc()).offset(params.offset).limit(params.size)
        )
        return list(result), PageMeta.from_total(params, total or 0)

    async def add(self, entity: T) -> T:
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def update(self, entity: T, values: Filters) -> T:
        for name, value in values.items():
            setattr(entity, name, value)
        await self.session.flush()
        return entity

    async def soft_delete(self, entity: T) -> None:
        entity.deleted_at = utcnow()
        await self.session.flush()

    async def hard_delete(self, entity: T) -> None:
        await self.session.delete(entity)
        await self.session.flush()
