
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictFloat, StrictInt, field_validator


ReceiptNumber = StrictInt | StrictFloat


class ReceiptSixFieldItemSchema(BaseModel):
    """Satu barang nota dengan enam field yang sama seperti input teks dan suara."""

    model_config = ConfigDict(extra="forbid", strict=True)

    item_name: str
    quantity: ReceiptNumber | None
    unit: str | None
    total_price: StrictInt | None
    date: str | None
    transaction_type: Literal["expense"]

    @field_validator("item_name")
    @classmethod
    def validate_item_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("item_name tidak boleh kosong")
        return value

    @field_validator("unit")
    @classmethod
    def normalize_unit(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, value: ReceiptNumber | None) -> ReceiptNumber | None:
        if value is not None and value <= 0:
            raise ValueError("quantity harus lebih besar dari nol")
        return value

    @field_validator("total_price")
    @classmethod
    def validate_total_price(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError("total_price tidak boleh negatif")
        return value

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return date.fromisoformat(value).isoformat()
        except (TypeError, ValueError) as exc:
            raise ValueError("date harus berformat YYYY-MM-DD atau null") from exc


class ReceiptSixFieldSchema(BaseModel):
    """Satu nota sebagai daftar barang enam field, tanpa merchant atau pajak."""

    model_config = ConfigDict(extra="forbid", strict=True)

    items: list[ReceiptSixFieldItemSchema]

    @field_validator("items")
    @classmethod
    def validate_items(
        cls,
        value: list[ReceiptSixFieldItemSchema],
    ) -> list[ReceiptSixFieldItemSchema]:
        if len(value) > 50:
            raise ValueError("items maksimal 50 baris")
        return value


RECEIPT_SIX_FIELD_ITEM_FIELDS = tuple(ReceiptSixFieldItemSchema.model_fields)
RECEIPT_SCHEMA_FIELDS = RECEIPT_SIX_FIELD_ITEM_FIELDS

