"""Document upload, listing, preview and lifecycle endpoints."""

from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from core import rbac
from core.deps import AuthDep, SessionDep
from core.exceptions import UnsupportedFileError
from models import AuditLog
from schemas import DocumentOut, DocumentStatusOut, OkOut, Page
from services import AuditService, DocumentService

router = APIRouter(prefix="/documents", tags=["Documents"])

# Declared before ``/{document_id}`` so "upload" is not parsed as an id.
@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    session: SessionDep,
    context: AuthDep,
    file: Annotated[UploadFile, File()],
) -> DocumentOut:
    """Store the file and enqueue background classification/extraction."""
    context.require(rbac.DOCUMENT_WRITE)
    if file.filename is None or not file.filename.strip():
        raise UnsupportedFileError("A filename is required.")

    # The size limit is enforced inside ``validate_upload`` before anything is
    # written to disk, so an oversized upload never reaches storage.
    data = await file.read()
    service = DocumentService(session)
    document = await service.upload(data=data, filename=file.filename, context=context)
    return DocumentOut.model_validate(document)


@router.get("", response_model=Page[DocumentOut])
async def list_documents(
    session: SessionDep,
    context: AuthDep,
    document_status: str | None = Query(default=None, alias="status"),
    document_type: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=256),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[DocumentOut]:
    context.require(rbac.DOCUMENT_READ)
    service = DocumentService(session)
    items, total = await service.list(
        context,
        status=document_status,
        document_type=document_type,
        search=search,
        limit=limit,
        offset=offset,
    )
    return Page[DocumentOut](
        items=[DocumentOut.model_validate(d) for d in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: str, session: SessionDep, context: AuthDep
) -> DocumentOut:
    context.require(rbac.DOCUMENT_READ)
    service = DocumentService(session)
    return DocumentOut.model_validate(await service.get(document_id, context))


@router.get("/{document_id}/file")
async def download_document(
    document_id: str, session: SessionDep, context: AuthDep
) -> Response:
    """Serve the original bytes for preview / download."""
    context.require(rbac.DOCUMENT_READ)
    service = DocumentService(session)
    document, data = await service.read_file(document_id, context)
    return Response(
        content=data,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{document.original_filename}"',
            "Content-Length": str(len(data)),
        },
    )


@router.get("/{document_id}/status", response_model=DocumentStatusOut)
async def document_status(
    document_id: str, session: SessionDep, context: AuthDep
) -> DocumentStatusOut:
    context.require(rbac.DOCUMENT_READ)
    service = DocumentService(session)
    document = await service.get(document_id, context)
    return DocumentStatusOut(
        id=document.id,
        processing_status=document.processing_status,  # type: ignore[arg-type]
        document_type=document.document_type,  # type: ignore[arg-type]
    )


@router.post("/{document_id}/retry", response_model=DocumentOut)
async def retry_document(
    document_id: str, session: SessionDep, context: AuthDep
) -> DocumentOut:
    context.require(rbac.DOCUMENT_WRITE)
    service = DocumentService(session)
    return DocumentOut.model_validate(await service.retry(document_id, context))


@router.delete("/{document_id}", response_model=OkOut)
async def delete_document(
    document_id: str, session: SessionDep, context: AuthDep
) -> OkOut:
    context.require(rbac.DOCUMENT_DELETE)
    service = DocumentService(session)
    await service.delete(document_id, context)
    return OkOut(message="Document deleted.")


@router.get("/{document_id}/audit")
async def document_audit(
    document_id: str, session: SessionDep, context: AuthDep
) -> list[dict]:
    context.require(rbac.AUDIT_READ)
    service = DocumentService(session)
    await service.get(document_id, context)  # tenant check
    entries: list[AuditLog] = await AuditService(session).list_for_document(
        document_id, context.organization_id
    )
    return [
        {
            "id": e.id,
            "action": e.action,
            "user_id": e.user_id,
            "metadata": e.metadata_json,
            "created_at": e.created_at.isoformat(),
        }
        for e in entries
    ]


__all__ = ["router"]
