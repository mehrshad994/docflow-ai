"""Duplicate detection: exact hash matches first, fuzzy field matches second.

Similarity is never treated as proof: a fuzzy hit is reported as
``possible_duplicate`` for a human to decide, only an identical file or an
identical (supplier, invoice number, amount) tuple is an exact duplicate.
"""

from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Document, Invoice, ValidationResult

EXACT = "exact_duplicate"
POSSIBLE = "possible_duplicate"
NONE = "no_duplicate_found"


def _decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


class DuplicateService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def check(
        self, *, document: Document, invoice: Invoice | None
    ) -> ValidationResult:
        level, reason, matched_id = await self._detect(document, invoice)
        status = {EXACT: "failed", POSSIBLE: "warning", NONE: "passed"}[level]

        # Replace any previous finding so a retry does not accumulate rows.
        await self._session.execute(
            delete(ValidationResult).where(
                ValidationResult.document_id == document.id,
                ValidationResult.validation_type == "duplicate",
            )
        )

        result = ValidationResult(
            document_id=document.id,
            validation_type="duplicate",
            field="document",
            status=status,
            message=reason,
            details={
                "duplicate_level": level,
                "matched_document_id": matched_id,
            },
        )
        self._session.add(result)
        await self._session.flush()
        return result

    async def _detect(
        self, document: Document, invoice: Invoice | None
    ) -> tuple[str, str, str | None]:
        # Documents that are still being processed have no invoice yet, so
        # comparing against them would flag both files as duplicates of each
        # other. Only already-processed documents are considered.
        processed = Document.processing_status.notin_(("uploaded", "queued", "processing"))

        # 1) Byte-identical file.
        twin = await self._session.scalar(
            select(Document).where(
                Document.organization_id == document.organization_id,
                Document.sha256_hash == document.sha256_hash,
                Document.id != document.id,
                processed,
            )
        )
        if twin is not None:
            return EXACT, f"Identical file already uploaded ({twin.original_filename}).", twin.id

        if invoice is None or not invoice.invoice_number:
            return NONE, "No invoice number available for a field-level comparison.", None

        # 2) Same supplier + invoice number + total: a re-scan of one invoice.
        candidates = (
            await self._session.scalars(
                select(Invoice)
                .join(Document, Document.id == Invoice.document_id)
                .where(
                    Invoice.organization_id == document.organization_id,
                    Invoice.invoice_number == invoice.invoice_number,
                    Invoice.id != invoice.id,
                    Document.id != document.id,
                    processed,
                )
            )
        ).all()

        for candidate in candidates:
            same_total = _decimal(candidate.total) == _decimal(invoice.total)
            same_supplier = candidate.supplier_id and candidate.supplier_id == invoice.supplier_id
            if same_total and same_supplier:
                return (
                    EXACT,
                    f"Invoice number {invoice.invoice_number} with the same supplier "
                    "and total already exists.",
                    candidate.document_id,
                )
            if same_total or same_supplier:
                return (
                    POSSIBLE,
                    f"Invoice number {invoice.invoice_number} matches an existing invoice "
                    "but supplier or total differs.",
                    candidate.document_id,
                )

        # 3) Same supplier and total but a different invoice number: possible
        #    duplicate (e.g. re-keyed document).
        if invoice.supplier_id and invoice.total is not None:
            near = await self._session.scalar(
                select(Invoice)
                .join(Document, Document.id == Invoice.document_id)
                .where(
                    Invoice.organization_id == document.organization_id,
                    Invoice.supplier_id == invoice.supplier_id,
                    Invoice.total == invoice.total,
                    Invoice.id != invoice.id,
                    Document.id != document.id,
                    processed,
                )
            )
            if near is not None:
                return (
                    POSSIBLE,
                    "Same supplier and total as an existing invoice with a "
                    "different invoice number.",
                    near.document_id,
                )

        return NONE, "No duplicate invoice found.", None


__all__ = ["DuplicateService", "EXACT", "NONE", "POSSIBLE"]
