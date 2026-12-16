"""Dashboard aggregates and the review queue."""

from fastapi import APIRouter

from core import rbac
from core.deps import AuthDep, SessionDep
from schemas import DashboardOut, DocumentOut
from services import ApprovalService, DashboardService

router = APIRouter(tags=["Dashboard"])


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(session: SessionDep, context: AuthDep) -> DashboardOut:
    context.require(rbac.DOCUMENT_READ)
    stats = await DashboardService(session).stats(context)
    return DashboardOut(**stats)


@router.get("/approvals/pending", response_model=list[DocumentOut])
async def pending_approvals(session: SessionDep, context: AuthDep) -> list[DocumentOut]:
    context.require(rbac.DOCUMENT_READ)
    documents = await ApprovalService(session).pending(context)
    return [DocumentOut.model_validate(d) for d in documents]


__all__ = ["router"]
