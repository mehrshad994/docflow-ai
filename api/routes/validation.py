"""Validation report and duplicate findings for one document."""

from fastapi import APIRouter

from core import rbac
from core.deps import AuthDep, SessionDep
from core.exceptions import NotFoundError
from models import DuplicateLevel, ValidationResult
from schemas import DuplicateCheckOut, ValidationResultOut, ValidationSummaryOut
from services import ExtractionService

router = APIRouter(prefix="/documents", tags=["Validation"])


def _level(status: str, details: dict | None) -> DuplicateLevel | None:
    if status == "failed":
        return DuplicateLevel.EXACT
    if status == "warning":
        return DuplicateLevel.POSSIBLE
    return DuplicateLevel.NONE


@router.get("/{document_id}/validation", response_model=ValidationSummaryOut)
async def get_validation(
    document_id: str, session: SessionDep, context: AuthDep
) -> ValidationSummaryOut:
    context.require(rbac.DOCUMENT_READ)
    service = ExtractionService(session)
    document = await service.get_document(document_id, context)

    from sqlalchemy import select

    results: list[ValidationResult] = list(
        (
            await session.scalars(
                select(ValidationResult)
                .where(ValidationResult.document_id == document.id)
                .order_by(ValidationResult.created_at)
            )
        ).all()
    )

    counts = {"passed": 0, "failed": 0, "warning": 0, "missing": 0}
    duplicate: ValidationResult | None = None
    for result in results:
        if result.validation_type == "duplicate":
            duplicate = result
        else:
            counts[result.status] = counts.get(result.status, 0) + 1

    return ValidationSummaryOut(
        document_id=document.id,
        is_valid=counts["failed"] == 0 and counts["missing"] == 0,
        passed=counts["passed"],
        failed=counts["failed"],
        warnings=counts["warning"],
        missing=counts["missing"],
        duplicate_level=_level(duplicate.status, duplicate.details) if duplicate else None,
        checks=[ValidationResultOut.model_validate(r) for r in results],
    )


@router.get("/{document_id}/duplicates", response_model=DuplicateCheckOut)
async def get_duplicates(
    document_id: str, session: SessionDep, context: AuthDep
) -> DuplicateCheckOut:
    context.require(rbac.DOCUMENT_READ)
    service = ExtractionService(session)
    document = await service.get_document(document_id, context)

    from sqlalchemy import select

    result = await session.scalar(
        select(ValidationResult).where(
            ValidationResult.document_id == document.id,
            ValidationResult.validation_type == "duplicate",
        )
    )
    if result is None:
        raise NotFoundError("Duplicate check has not run for this document.")

    details = result.details or {}
    return DuplicateCheckOut(
        document_id=document.id,
        duplicate_level=_level(result.status, details) or DuplicateLevel.NONE,
        matched_document_id=details.get("matched_document_id"),
        matched_invoice_number=None,
        reason=result.message or "",
    )


__all__ = ["router"]
