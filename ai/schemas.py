"""Structured output contracts for the AI layer.

Every model the LLM is asked to produce is defined here once: the same schema
validates the provider response, drives JSON-schema structured output, and
defines what the pipeline is allowed to persist. Nothing that is not in these
models can enter the database.
"""

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field


class DocumentTypeLabel(StrEnum):
    PURCHASE_INVOICE = "purchase_invoice"
    SALES_INVOICE = "sales_invoice"
    PURCHASE_ORDER = "purchase_order"
    RECEIPT = "receipt"
    CREDIT_NOTE = "credit_note"
    DELIVERY_NOTE = "delivery_note"
    UNKNOWN = "unknown"


class ClassificationResult(BaseModel):
    document_type: DocumentTypeLabel = DocumentTypeLabel.UNKNOWN
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = ""


class SupplierData(BaseModel):
    name: str | None = None
    tax_id: str | None = None
    address: str | None = None


class BuyerData(BaseModel):
    name: str | None = None
    tax_id: str | None = None


class LineItemData(BaseModel):
    description: str | None = None
    product_code: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    discount: Decimal | None = None
    tax_rate: Decimal | None = None
    line_total: Decimal | None = None


class InvoiceData(BaseModel):
    """One extracted invoice. Absent information stays ``None``: the model is
    explicitly instructed never to invent values."""

    invoice_number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    supplier: SupplierData = Field(default_factory=SupplierData)
    buyer: BuyerData = Field(default_factory=BuyerData)
    subtotal: Decimal | None = None
    discount: Decimal | None = None
    tax_rate: Decimal | None = None
    tax_amount: Decimal | None = None
    total: Decimal | None = None
    items: list[LineItemData] = Field(default_factory=list)
    # Optional per-field signals returned by the provider.
    field_confidence: dict[str, float] = Field(default_factory=dict)
    field_evidence: dict[str, str] = Field(default_factory=dict)


class ExtractionResult(BaseModel):
    invoice: InvoiceData = Field(default_factory=InvoiceData)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    notes: str = ""


__all__ = [
    "BuyerData",
    "ClassificationResult",
    "DocumentTypeLabel",
    "ExtractionResult",
    "InvoiceData",
    "LineItemData",
    "SupplierData",
]
