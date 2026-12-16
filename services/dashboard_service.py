"""Dashboard aggregates (single tenant, single query per metric)."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import AuthContext
from models import Document, ValidationResult


class DashboardService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def stats(self, context: AuthContext) -> dict:
        org = context.organization_id

        status_rows = await self._session.execute(
            select(Document.processing_status, func.count())
            .where(Document.organization_id == org)
            .group_by(Document.processing_status)
        )
        by_status = {status: count for status, count in status_rows.all()}

        duplicate_warnings = await self._session.scalar(
            select(func.count())
            .select_from(ValidationResult)
            .join(Document, Document.id == ValidationResult.document_id)
            .where(
                Document.organization_id == org,
                ValidationResult.validation_type == "duplicate",
                ValidationResult.status.in_(["failed", "warning"]),
            )
        )
        validation_errors = await self._session.scalar(
            select(func.count())
            .select_from(ValidationResult)
            .join(Document, Document.id == ValidationResult.document_id)
            .where(
                Document.organization_id == org,
                ValidationResult.status == "failed",
                ValidationResult.validation_type != "duplicate",
            )
        )

        return {
            "total_documents": sum(by_status.values()),
            "processed_documents": by_status.get("approved", 0)
            + by_status.get("needs_review", 0),
            "pending_reviews": by_status.get("needs_review", 0),
            "failed_documents": by_status.get("failed", 0),
            "duplicate_warnings": int(duplicate_warnings or 0),
            "validation_errors": int(validation_errors or 0),
            "approved_documents": by_status.get("approved", 0),
        }


__all__ = ["DashboardService"]
