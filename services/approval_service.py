"""Human review: approve, reject or request correction."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import AuthContext
from core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from models import Approval, Document, Invoice
from services.audit_service import AuditService

# Only these statuses represent a finished, reviewable extraction.
DECIDABLE_STATUSES = frozenset({"extracted", "needs_review"})

# ApprovalStatus value -> resulting document status.
ACTION_TO_STATUS = {
    "approved": "approved",
    "rejected": "rejected",
    "needs_correction": "needs_review",
}


class ApprovalService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._audit = AuditService(session)

    async def decide(
        self,
        *,
        document_id: str,
        action: str,
        comment: str | None,
        context: AuthContext,
    ) -> Document:
        if action not in ACTION_TO_STATUS:
            raise ValidationFailedError(
                f"Unknown approval action '{action}'.",
                details={"allowed": sorted(ACTION_TO_STATUS)},
            )

        document = await self._session.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.organization_id == context.organization_id,
            )
        )
        if document is None:
            raise NotFoundError("Document not found.")
        if document.processing_status not in DECIDABLE_STATUSES:
            raise ConflictError(
                f"Document in status '{document.processing_status}' cannot be reviewed."
            )

        new_status = ACTION_TO_STATUS[action]
        previous_status = document.processing_status
        document.processing_status = new_status
        await self._session.flush()

        invoice = await self._session.scalar(
            select(Invoice).where(Invoice.document_id == document.id)
        )
        if invoice is not None:
            invoice.approval_status = (
                "approved" if new_status == "approved" else
                "rejected" if new_status == "rejected" else
                "pending_review"
            )
            await self._session.flush()

        approval = Approval(
            document_id=document.id,
            organization_id=context.organization_id,
            reviewer_id=context.user_id,
            status=new_status,
            comment=comment,
        )
        self._session.add(approval)
        await self._session.flush()

        await self._audit.record(
            action=f"document.{action}",
            resource_type="document",
            resource_id=document.id,
            organization_id=context.organization_id,
            user_id=context.user_id,
            metadata={
                "previous_status": previous_status,
                "new_status": new_status,
                "comment": comment,
            },
        )
        return document

    async def history(self, document_id: str, context: AuthContext) -> list[Approval]:
        result = await self._session.scalars(
            select(Approval)
            .where(
                Approval.document_id == document_id,
                Approval.organization_id == context.organization_id,
            )
            .order_by(Approval.created_at.desc())
        )
        return list(result.all())

    async def pending(self, context: AuthContext) -> list[Document]:
        result = await self._session.scalars(
            select(Document).where(
                Document.organization_id == context.organization_id,
                Document.processing_status == "needs_review",
            )
        )
        return list(result.all())


__all__ = ["ACTION_TO_STATUS", "ApprovalService", "DECIDABLE_STATUSES"]
