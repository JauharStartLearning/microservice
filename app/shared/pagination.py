from collections.abc import Mapping
from typing import Annotated, Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from app.shared.exceptions import BadRequest


class PageParams(BaseModel):
    page: Annotated[int, Field(ge=1)] = 1
    size: Annotated[int, Field(ge=1, le=100)] = 20

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.size


class PageMeta(BaseModel):
    page: int
    size: int
    total: int
    total_pages: int

    @classmethod
    def from_total(cls, params: PageParams, total: int) -> PageMeta:
        return cls(
            page=params.page,
            size=params.size,
            total=total,
            total_pages=(total + params.size - 1) // params.size,
        )


def sort_expression(
    sort: str, allowed: Mapping[str, InstrumentedAttribute[Any]]
) -> ColumnElement[Any]:
    name = sort.removeprefix("-")
    if name not in allowed:
        raise BadRequest("Unsupported sort field", error_code="INVALID_SORT")
    column = allowed[name]
    return column.desc() if sort.startswith("-") else column.asc()
