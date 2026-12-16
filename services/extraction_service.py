"""Reading and hand-editing extracted data.

Manual edits are recorded per field (``is_manual_edit``) and always win over
model output, then the rule engine re-runs so the validation report reflects
what the reviewer actually sees.
"""

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai.schemas import InvoiceData, SupplierData
from core.deps import AuthContext
from core.exceptions import NotFoundError, ValidationFailedError
from models import Document, ExtractedField, Invoice, InvoiceLineItem, Supplier
from services.audit_service import AuditService
from services.validation_engine import ValidationEngine


def normalize_name(name: str) -> str:
    """Lower-cased, whitespace-collapsed key used for supplier deduplication."""
    return " ".join(name.lower().split())

# Fields that mirror directly onto an Invoice column.
_INVOICE_FIELDS = {
    "invoice_number",
    "issue_date",
    "due_date",
    "currency",
    "subtotal",
    "discount",
    "tax_rate",
    "tax_amount",
    "total",
}

_NUMERIC_FIELDS = {"subtotal", "discount", "tax_rate", "tax_amount", "total"}


class ExtractionService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._audit = AuditService(session)
        self._validation = ValidationEngine(session)

    async def get_document(self, document_id: str, context: AuthContext) -> Document:
        document = await self._session.scalar(
            select(Document)
            .options(selectinload(Document.extracted_fields))
            .where(
                Document.id == document_id,
                Document.organization_id == context.organization_id,
            )
        )
        if document is None:
            raise NotFoundError("Document not found.")
        return document

    async def get_invoice(self, document_id: str) -> Invoice | None:
        return await self._session.scalar(
            select(Invoice)
            .options(selectinload(Invoice.line_items), selectinload(Invoice.supplier))
            .where(Invoice.document_id == document_id)
        )

    async def update_field(
        self,
        *,
        document_id: str,
        field_name: str,
        value: str | None,
        context: AuthContext,
    ) -> dict[str, Any]:
        document = await self.get_document(document_id, context)
        invoice = await self.get_invoice(document.id)

        field = await self._session.scalar(
            select(ExtractedField).where(
                ExtractedField.document_id == document.id,
                ExtractedField.field_name == field_name,
            )
        )
        if field is None:
            # Accept edits for fields the model never produced: the row is
            # created so the reviewer's input is still auditable.
            field = ExtractedField(
                document_id=document.id,
                field_name=field_name,
                confidence=1.0,
                validation_status="passed",
            )
            self._session.add(field)

        previous_value = field.field_value
        field.field_value = value
        field.is_manual_edit = True
        field.confidence = 1.0
        if value is None:
            field.validation_status = "missing"

        await self._apply_to_invoice(invoice, field_name, value)
        await self._session.flush()

        if invoice is not None:
            await self._validation.validate_invoice(
                document=document, invoice=invoice, replace_existing=True
            )

        await self._audit.record(
            action="field.edited",
            resource_type="document",
            resource_id=document.id,
            organization_id=context.organization_id,
            user_id=context.user_id,
            metadata={
                "field": field_name,
                "previous_value": previous_value,
                "new_value": value,
            },
        )
        return {"field_name": field_name, "value": value, "previous_value": previous_value}

    async def _apply_to_invoice(
        self, invoice: Invoice | None, field_name: str, value: str | None
    ) -> None:
        if invoice is None:
            return

        if field_name.startswith("supplier."):
            supplier = invoice.supplier
            if supplier is None:
                return
            attribute = field_name.split(".", 1)[1]
            if attribute in {"name", "tax_id", "address"}:
                setattr(supplier, attribute, value)
            return

        if field_name not in _INVOICE_FIELDS:
            return

        if field_name in _NUMERIC_FIELDS:
            setattr(invoice, field_name, _to_decimal(value))
        else:
            setattr(invoice, field_name, value)

    async def clear_extractions(self, document_id: str) -> None:
        """Drop previous field rows before a re-extraction (retry flow)."""
        await self._session.execute(
            delete(ExtractedField).where(ExtractedField.document_id == document_id)
        )

    async def save_invoice(
        self,
        *,
        document: Document,
        organization_id: str,
        payload: InvoiceData,
    ) -> Invoice:
        """Insert or update the invoice (and its line items) for a document."""
        invoice = await self.get_invoice(document.id)
        if invoice is None:
            invoice = Invoice(
                document_id=document.id,
                organization_id=organization_id,
                approval_status="pending_review",
                # Initialise the collection explicitly: touching an unloaded
                # relationship would trigger a lazy load, which must never
                # happen outside an awaited greenlet.
                line_items=[],
            )
            self._session.add(invoice)
            await self._session.flush()

        invoice.invoice_number = payload.invoice_number
        invoice.issue_date = payload.issue_date
        invoice.due_date = payload.due_date
        invoice.currency = payload.currency
        invoice.subtotal = payload.subtotal
        invoice.discount = payload.discount
        invoice.tax_rate = payload.tax_rate
        invoice.tax_amount = payload.tax_amount
        invoice.total = payload.total
        invoice.supplier_id = await self._resolve_supplier(
            organization_id, payload.supplier
        )

        # Rebuilding the collection is safe: ``cascade="all, delete-orphan"``
        # removes the previous rows instead of leaving orphans behind.
        invoice.line_items.clear()
        for position, item in enumerate(payload.items, start=1):
            invoice.line_items.append(
                InvoiceLineItem(
                    position=position,
                    description=item.description,
                    product_code=item.product_code,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    discount=item.discount,
                    tax_rate=item.tax_rate,
                    line_total=item.line_total,
                )
            )
        await self._session.flush()
        return invoice

    async def _resolve_supplier(
        self, organization_id: str, supplier: SupplierData
    ) -> str | None:
        name = (supplier.name or "").strip()
        if not name:
            return None

        normalized = normalize_name(name)
        existing = await self._session.scalar(
            select(Supplier).where(
                Supplier.organization_id == organization_id,
                Supplier.normalized_name == normalized,
            )
        )
        if existing is not None:
            if supplier.tax_id and not existing.tax_id:
                existing.tax_id = supplier.tax_id
            if supplier.address and not existing.address:
                existing.address = supplier.address
            await self._session.flush()
            return existing.id

        created = Supplier(
            organization_id=organization_id,
            name=name,
            normalized_name=normalized,
            tax_id=supplier.tax_id,
            address=supplier.address,
        )
        self._session.add(created)
        await self._session.flush()
        return created.id

    async def save_fields(
        self, document_id: str, fields: dict[str, dict[str, Any]]
    ) -> list[ExtractedField]:
        """Persist per-field value/confidence/evidence produced by extraction."""
        await self.clear_extractions(document_id)
        rows: list[ExtractedField] = []
        for name, payload in fields.items():
            row = ExtractedField(
                document_id=document_id,
                field_name=name,
                field_value=payload.get("value"),
                confidence=float(payload.get("confidence") or 0.0),
                evidence_text=payload.get("evidence"),
                evidence_page=payload.get("page"),
                validation_status=payload.get("status", "missing"),
            )
            self._session.add(row)
            rows.append(row)
        await self._session.flush()
        return rows


def _to_decimal(value: str | None) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValidationFailedError(
            f"'{value}' is not a valid number.", details={"value": value}
        ) from exc


__all__ = ["ExtractionService", "normalize_name"]
