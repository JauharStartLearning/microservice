from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
    model_validator,
)

from app.shared.pagination import PageParams


def reject_float(value: Any) -> Any:
    if isinstance(value, (float, bool)):
        raise ValueError("Send money as a decimal string, for example '12.50'")
    return value


type Money = Annotated[
    Decimal,
    BeforeValidator(reject_float),
    Field(ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False),
]
type SKU = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
type ProductName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
type Stock = Annotated[int, Field(ge=0, le=2147483647, strict=True)]
type Sort = Literal["name", "-name", "price", "-price", "created_at", "-created_at"]


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: SKU
    name: ProductName
    description: str | None = Field(default=None, max_length=16000)
    price: Money
    stock: Stock = 0
    is_active: bool = True


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: SKU | None = None
    name: ProductName | None = None
    description: str | None = Field(default=None, max_length=16000)
    price: Money | None = None
    stock: Stock | None = None
    is_active: bool | None = None

    @field_validator("sku", "name", "price", "stock", "is_active", mode="before")
    @classmethod
    def reject_explicit_null(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("This field cannot be null; omit it to preserve the value")
        return value


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    public_id: UUID
    sku: str
    name: str
    description: str | None
    price: Decimal
    stock: int
    is_active: bool
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime

    @field_serializer("price")
    def serialize_price(self, value: Decimal) -> str:
        return format(value, ".2f")


class ProductFilter(PageParams):
    model_config = ConfigDict(extra="forbid")

    is_active: bool | None = None
    min_price: Money | None = None
    max_price: Money | None = None
    q: str | None = Field(default=None, min_length=1, max_length=200)
    sort: Sort = "-created_at"

    @model_validator(mode="after")
    def validate_price_range(self) -> Self:
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must not exceed max_price")
        return self
