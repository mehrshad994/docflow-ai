"""Extraction output schemas: what the API returns and accepts for editing."""

from pydantic import BaseModel, Field


class LineItemOut(BaseModel):
    id: str
    position: int
    description: str | None = None
    product_code: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    discount: float | None = None
    tax_rate: float | None = None
    line_total: float | None = None


class LineItemUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=2000)
    product_code: str | None = Field(default=None, max_length=128)
    quantity: float | None = Field(default=None, ge=0)
    unit_price: float | None = Field(default=None, ge=0)
    discount: float | None = Field(default=None, ge=0)
    tax_rate: float | None = Field(default=None, ge=0, le=100)
    line_total: float | None = Field(default=None, ge=0)


class SupplierOut(BaseModel):
    id: str
    name: str
    tax_id: str | None = None
    address: str | None = None

    model_config = {"from_attributes": True}


class FieldOut(BaseModel):
    field_name: str
    field_value: str | None = None
    confidence: float
    evidence_text: str | None = None
    evidence_page: int | None = None
    validation_status: str
    is_manual_edit: bool

    model_config = {"from_attributes": True}


class FieldUpdateIn(BaseModel):
    field_value: str | None = Field(default=None, max_length=8000)


class InvoiceOut(BaseModel):
    id: str
    supplier: SupplierOut | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    subtotal: float | None = None
    discount: float | None = None
    tax_rate: float | None = None
    tax_amount: float | None = None
    total: float | None = None
    approval_status: str
    line_items: list[LineItemOut] = []


class ExtractionOut(BaseModel):
    document_id: str
    document_type: str
    fields: list[FieldOut]
    invoice: InvoiceOut | None = None
    extraction_confidence: float | None = None


__all__ = [
    "LineItemOut",
    "LineItemUpdate",
    "SupplierOut",
    "FieldOut",
    "FieldUpdateIn",
    "InvoiceOut",
    "ExtractionOut",
]
