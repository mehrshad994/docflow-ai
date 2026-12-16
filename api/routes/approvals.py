"""Human review queue and approval decisions."""

from fastapi import APIRouter

from core import rbac
from core.deps import AuthDep, SessionDep
from schemas import ApprovalIn, ApprovalOut, DocumentOut
from services import ApprovalService

router = APIRouter(prefix="/documents", tags=["Approvals"])


@router.get("/{document_id}/approvals", response_model=list[ApprovalOut])
async def approval_history(
    document_id: str, session: SessionDep, context: AuthDep
) -> list[ApprovalOut]:
    context.require(rbac.DOCUMENT_READ)
    service = ApprovalService(session)
    return [ApprovalOut.model_validate(a) for a in await service.history(document_id, context)]


@router.post("/{document_id}/approval", response_model=DocumentOut)
async def decide(
    document_id: str,
    payload: ApprovalIn,
    session: SessionDep,
    context: AuthDep,
) -> DocumentOut:
    """Approve, reject or send a document back for correction."""
    context.require(rbac.APPROVAL_DECIDE)
    service = ApprovalService(session)
    document = await service.decide(
        document_id=document_id,
        action=payload.status.value,
        comment=payload.comment,
        context=context,
    )
    return DocumentOut.model_validate(document)


__all__ = ["router"]
