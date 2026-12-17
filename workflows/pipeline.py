"""End-to-end processing of one uploaded document.

The pipeline is deliberately linear and every step updates the document status,
so a failure at step N leaves the document in a state the API can report and
the worker can retry.
"""

from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from ai import AIService
from ai.providers import AIProvider
from ai.schemas import InvoiceData
from core.exceptions import ProviderError
from core.logging import get_logger
from core.storage import LocalStorage
from document_processing.ocr import OCREngineUnavailable, run_ocr
from document_processing.parsers import parse_bytes
from document_processing.preprocessors import preprocess_for_ocr
from models import Document, DocumentPage
from repositories import DocumentRepository
from services import (
    DuplicateService,
    ExtractionService,
    ValidationEngine,
)

logger = get_logger(__name__)

# Types for which a structured invoice extraction is attempted.
INVOICE_LIKE = frozenset({"purchase_invoice", "sales_invoice", "credit_note", "receipt"})

_HEADER_FIELDS = (
    "invoice_number",
    "issue_date",
    "due_date",
    "currency",
    "subtotal",
    "discount",
    "tax_rate",
    "tax_amount",
    "total",
)


class DocumentPipeline:
    def __init__(
        self,
        session: AsyncSession,
        *,
        storage: LocalStorage | None = None,
        provider: AIProvider | None = None,
    ) -> None:
        self._session = session
        self._storage = storage or LocalStorage()
        self._documents = DocumentRepository(session)
        self._extraction = ExtractionService(session)
        self._validation = ValidationEngine(session)
        self._duplicates = DuplicateService(session)
        self._ai = AIService(session, provider)

    async def run(self, document_id: str, organization_id: str) -> str:
        """Process one document and return its final status."""
        document = await self._documents.get(document_id, organization_id)
        if document is None:
            raise LookupError(f"Document {document_id} not found in this organization.")

        await self._documents.update_status(document, "processing")
        await self._session.commit()

        try:
            status = await self._process(document)
        except OCREngineUnavailable as exc:
            await self._fail(document, str(exc))
            raise
        except ProviderError as exc:
            # AI availability problems are retried by the job queue; the
            # document keeps a clear, user-visible reason.
            await self._fail(document, exc.message)
            raise
        except Exception as exc:  # noqa: BLE001 - any step may fail
            logger.exception("Processing failed for document %s", document.id)
            await self._fail(document, f"{type(exc).__name__}: {exc}")
            raise

        await self._documents.update_status(document, status)
        await self._session.commit()
        return status

    # ------------------------------------------------------------------ steps
    async def _process(self, document: Document) -> str:
        raw = self._storage.read(document.storage_key)
        parsed = parse_bytes(raw, document.mime_type)

        if parsed.needs_ocr:
            await self._apply_ocr(parsed, document)

        await self._save_pages(document, parsed)

        text = parsed.text.strip()
        if not text:
            await self._fail(document, "No text could be extracted from the document.")
            raise ValueError("No extractable text")

        classification = await self._ai.classify(
            text, document_id=document.id, organization_id=document.organization_id
        )
        document.document_type = classification.document_type.value
        await self._session.flush()

        if classification.document_type.value not in INVOICE_LIKE:
            # Not an invoice: keep the classification, skip invoice extraction,
            # and hand it to a human instead of inventing data.
            await self._extraction.save_fields(document.id, {})
            return "needs_review"

        result = await self._ai.extract_invoice(
            text, document_id=document.id, organization_id=document.organization_id
        )
        invoice = await self._extraction.save_invoice(
            document=document,
            organization_id=document.organization_id,
            payload=result.invoice,
        )
        await self._extraction.save_fields(document.id, _field_payloads(result.invoice))

        checks = await self._validation.validate_invoice(
            document=document, invoice=invoice, replace_existing=True
        )
        duplicate = await self._duplicates.check(document=document, invoice=invoice)

        blocking = self._validation.has_blocking_issues(checks) or duplicate.status in {
            "failed",
            "warning",
        }
        return "needs_review" if blocking else "extracted"

    async def _apply_ocr(self, parsed, document: Document) -> None:
        """Replace empty pages with OCR output (scanned PDF or image)."""
        if document.mime_type in {"image/png", "image/jpeg"}:
            raw = self._storage.read(document.storage_key)
            result = run_ocr(preprocess_for_ocr(raw))
            parsed.pages[0].text = result.text
            parsed.pages[0].method = result.engine
            return

        images = parsed.page_images or []
        if not images:
            raise OCREngineUnavailable(
                "The PDF has no text layer and no extractable images to OCR."
            )
        for page_number, image_bytes in images:
            result = run_ocr(preprocess_for_ocr(image_bytes))
            for page in parsed.pages:
                if page.page_number == page_number:
                    page.text = result.text
                    page.method = result.engine

    async def _save_pages(self, document: Document, parsed) -> None:
        await self._session.execute(
            delete(DocumentPage).where(DocumentPage.document_id == document.id)
        )
        document.page_count = parsed.page_count
        for page in parsed.pages:
            self._session.add(
                DocumentPage(
                    document_id=document.id,
                    page_number=page.page_number,
                    extracted_text=page.text,
                    extraction_method=page.method,
                    char_count=len(page.text),
                )
            )
        await self._session.flush()

    async def _fail(self, document: Document, message: str) -> None:
        await self._documents.update_status(document, "failed", error=message[:4000])
        await self._session.commit()


def _field_payloads(data: InvoiceData) -> dict[str, dict[str, Any]]:
    """Map the extraction result onto ``ExtractedField`` rows."""
    payloads: dict[str, dict[str, Any]] = {}

    for name in _HEADER_FIELDS:
        value = getattr(data, name)
        payloads[name] = {
            "value": None if value is None else str(value),
            "confidence": float(data.field_confidence.get(name, 0.7 if value else 0.0)),
            "evidence": data.field_evidence.get(name),
            "status": "passed" if value is not None else "missing",
        }

    for attribute in ("name", "tax_id", "address"):
        value = getattr(data.supplier, attribute)
        payloads[f"supplier.{attribute}"] = {
            "value": value,
            "confidence": float(data.field_confidence.get(f"supplier_{attribute}", 0.7 if value else 0.0)),
            "evidence": data.field_evidence.get(f"supplier_{attribute}"),
            "status": "passed" if value else "missing",
        }

    for index, item in enumerate(data.items, start=1):
        for attribute in ("description", "quantity", "unit_price", "line_total"):
            value = getattr(item, attribute)
            key = f"items[{index}].{attribute}"
            payloads[key] = {
                "value": None if value is None else str(value),
                "confidence": float(
                    data.field_confidence.get(key, 0.7 if value is not None else 0.0)
                ),
                "evidence": data.field_evidence.get(key),
                "status": "passed" if value is not None else "missing",
            }

    return payloads


__all__ = ["DocumentPipeline", "INVOICE_LIKE"]
