"""Structured output contracts for the AI layer.

Every model the LLM is asked to produce is defined here once: the same schema
validates the provider response, drives JSON-schema structured output, and
defines what the pipeline is allowed to persist. Nothing that is not in these
models can enter the database.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, WithJsonSchema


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


def _normalize_signal_key(name: str) -> str:
    """Map the key names models invent onto the keys the pipeline looks up.

    The prompt asks for ``supplier_name`` but models often answer
    ``supplier.name`` (or ``Supplier Name``); normalizing here keeps evidence
    and confidence attached to the field it belongs to instead of being
    silently dropped. Line-item keys keep (or recover) their dotted form
    (``items[1].description``), which is what the pipeline looks up — only
    the party prefixes (``supplier.``/``buyer.``) collapse to underscores.
    """
    key = name.strip().lower().replace(" ", "_")
    if key.startswith("line_items["):
        key = "items[" + key[len("line_items[") :]
    if key.startswith("items["):
        head, sep, rest = key.partition("]")
        if sep and rest and not rest.startswith("."):
            # Model wrote ``items[1]_description``; canonical is dotted.
            key = f"{head}].{rest.lstrip('_')}"
        return key
    if "." in key:
        prefix, _, rest = key.partition(".")
        key = f"{prefix}_{rest}"
    return key


def _signals_to_map(value: object) -> object:
    """Fold the wire form of the per-field signal maps into a dict.

    Gemini cannot fill a free-form object: an object with no declared
    properties comes back as ``{}``, which is why ``field_confidence`` and
    ``field_evidence`` used to arrive empty from the real provider (every
    field then showed the fabricated 0.7 default). They therefore travel as
    arrays of ``{"field": ..., "value": ...}`` entries — a shape Gemini does
    fill — and are converted back to the mapping the pipeline reads. A plain
    mapping (what the mock provider emits) passes through unchanged.
    """
    if not isinstance(value, list):
        return value
    mapped: dict[str, object] = {}
    for entry in value:
        if not isinstance(entry, dict):
            continue
        name = entry.get("field")
        signal = entry.get("value")
        # A null signal carries no information; dropping it keeps the value
        # type of the mapping honest instead of failing validation.
        if isinstance(name, str) and name.strip() and signal is not None:
            mapped[_normalize_signal_key(name)] = signal
    return mapped


def _signal_entries_schema(value_type: str) -> dict:
    """JSON schema for the array-of-entries wire form sent to providers."""
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {"field": {"type": "string"}, "value": {"type": value_type}},
            "required": ["field", "value"],
        },
    }


#: Per-field confidence (0..1) — array on the wire, mapping in Python.
FieldConfidenceMap = Annotated[
    dict[str, float],
    BeforeValidator(_signals_to_map),
    WithJsonSchema(_signal_entries_schema("number")),
]

#: Per-field evidence — the exact document text that justifies the value.
FieldEvidenceMap = Annotated[
    dict[str, str],
    BeforeValidator(_signals_to_map),
    WithJsonSchema(_signal_entries_schema("string")),
]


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
    # Per-field signals returned by the provider (wire form: array of entries).
    field_confidence: FieldConfidenceMap = Field(default_factory=dict)
    field_evidence: FieldEvidenceMap = Field(default_factory=dict)


class ExtractionResult(BaseModel):
    invoice: InvoiceData = Field(default_factory=InvoiceData)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    notes: str = ""


__all__ = [
    "BuyerData",
    "ClassificationResult",
    "DocumentTypeLabel",
    "ExtractionResult",
    "FieldConfidenceMap",
    "FieldEvidenceMap",
    "InvoiceData",
    "LineItemData",
    "SupplierData",
]
