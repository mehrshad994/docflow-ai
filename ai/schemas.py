"""Structured output contracts for the AI layer.

Every model the LLM is asked to produce is defined here once: the same schema
validates the provider response, drives JSON-schema structured output, and
defines what the pipeline is allowed to persist. Nothing that is not in these
models can enter the database.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field


def _blank_to_none(value: object) -> object:
    """Treat blank strings as absent.

    Models sometimes emit ``""`` for a field the document does not contain;
    the contract for absent data is ``None`` (a SQL NULL), never an empty
    string — so blank strings are normalized at the schema boundary, before
    anything can be validated, persisted or compared.
    """
    if isinstance(value, str) and not value.strip():
        return None
    return value


#: Optional free-text field: blank strings are coerced to ``None``.
OptionalText = Annotated[str | None, BeforeValidator(_blank_to_none)]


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
    name: OptionalText = None
    tax_id: OptionalText = None
    address: OptionalText = None


class BuyerData(BaseModel):
    name: OptionalText = None
    tax_id: OptionalText = None


class LineItemData(BaseModel):
    description: OptionalText = None
    product_code: OptionalText = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    discount: Decimal | None = None
    tax_rate: Decimal | None = None
    line_total: Decimal | None = None


class InvoiceData(BaseModel):
    """One extracted invoice. Absent information stays ``None``: the model is
    explicitly instructed never to invent values."""

    invoice_number: OptionalText = None
    issue_date: OptionalText = None
    due_date: OptionalText = None
    currency: OptionalText = None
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
