"""Extraction results: read what the model produced, correct it by hand."""

from fastapi import APIRouter

from core import rbac
from core.deps import AuthDep, SessionDep
from schemas import ExtractionOut, FieldOut, FieldUpdateIn, InvoiceOut, LineItemOut, SupplierOut
from services import ExtractionService

router = APIRouter(prefix="/documents", tags=["Extraction"])


def _invoice_out(invoice) -> InvoiceOut:
    if invoice is None:
        return InvoiceOut(id="")
    return InvoiceOut(
        id=invoice.id,
        supplier=SupplierOut.model_validate(invoice.supplier) if invoice.supplier else None,
        invoice_number=invoice.invoice_number,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        currency=invoice.currency,
        subtotal=float(invoice.subtotal) if invoice.subtotal is not None else None,
        discount=float(invoice.discount) if invoice.discount is not None else None,
        tax_rate=float(invoice.tax_rate) if invoice.tax_rate is not None else None,
        tax_amount=float(invoice.tax_amount) if invoice.tax_amount is not None else None,
        total=float(invoice.total) if invoice.total is not None else None,
        approval_status=invoice.approval_status,
        line_items=[
            LineItemOut(
                id=item.id,
                position=item.position,
                description=item.description,
                product_code=item.product_code,
                quantity=float(item.quantity) if item.quantity is not None else None,
                unit_price=float(item.unit_price) if item.unit_price is not None else None,
                discount=float(item.discount) if item.discount is not None else None,
                tax_rate=float(item.tax_rate) if item.tax_rate is not None else None,
                line_total=float(item.line_total) if item.line_total is not None else None,
            )
            for item in invoice.line_items
        ],
    )


@router.get("/{document_id}/extraction", response_model=ExtractionOut)
async def get_extraction(
    document_id: str, session: SessionDep, context: AuthDep
) -> ExtractionOut:
    context.require(rbac.DOCUMENT_READ)
    service = ExtractionService(session)
    document = await service.get_document(document_id, context)
    invoice = await service.get_invoice(document.id)

    confidence = 0.0
    scored = [f for f in document.extracted_fields if f.confidence]
    if scored:
        confidence = round(sum(f.confidence for f in scored) / len(scored), 3)

    return ExtractionOut(
        document_id=document.id,
        document_type=document.document_type,
        fields=[FieldOut.model_validate(f) for f in document.extracted_fields],
        invoice=_invoice_out(invoice),
        extraction_confidence=confidence,
    )


@router.patch("/{document_id}/extraction/fields/{field_name}", response_model=FieldOut)
async def update_field(
    document_id: str,
    field_name: str,
    payload: FieldUpdateIn,
    session: SessionDep,
    context: AuthDep,
) -> FieldOut:
    """Correct a single extracted value; validation re-runs immediately."""
    context.require(rbac.EXTRACTION_EDIT)
    service = ExtractionService(session)
    await service.update_field(
        document_id=document_id,
        field_name=field_name,
        value=payload.field_value,
        context=context,
    )
    document = await service.get_document(document_id, context)
    for field in document.extracted_fields:
        if field.field_name == field_name:
            return FieldOut.model_validate(field)
    # The field row is always created by update_field; this is unreachable.
    raise AssertionError("field row missing after update")  # pragma: no cover


__all__ = ["router"]
