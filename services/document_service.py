"""Document lifecycle: upload, listing, retry and deletion."""

import hashlib

from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.deps import AuthContext
from core.exceptions import ConflictError, NotFoundError
from core.logging import get_logger
from core.storage import LocalStorage, validate_upload
from models import Document, JobType
from repositories import DocumentRepository, JobRepository
from services.audit_service import AuditService

logger = get_logger(__name__)


class DocumentService:
    def __init__(self, session: AsyncSession, storage: LocalStorage | None = None) -> None:
        self._session = session
        self._documents = DocumentRepository(session)
        self._jobs = JobRepository(session)
        self._audit = AuditService(session)
        self._storage = storage or LocalStorage()

    async def upload(
        self,
        *,
        data: bytes,
        filename: str,
        context: AuthContext,
    ) -> Document:
        """Validate, persist and queue a document for background processing."""
        extension, mime_type = validate_upload(data, filename)

        sha256_hash = hashlib.sha256(data).hexdigest()
        existing = await self._documents.find_by_sha256(
            context.organization_id, sha256_hash
        )
        if existing is not None:
            # The file is stored once and referenced again: uploading an
            # identical file is not an error, it is a duplicate the duplicate
            # detector will report on.
            logger.info("Duplicate upload detected: %s", existing.id)

        storage_key = self._storage.save(context.organization_id, data, extension)

        document = Document(
            organization_id=context.organization_id,
            uploaded_by=context.user_id,
            original_filename=filename[:512],
            storage_key=storage_key,
            mime_type=mime_type,
            file_size=len(data),
            sha256_hash=sha256_hash,
            document_type="unknown",
            processing_status="uploaded",
        )
        await self._documents.add(document)

        await self._jobs.enqueue(
            JobType.PROCESS_DOCUMENT.value,
            {"document_id": document.id},
            document_id=document.id,
            organization_id=context.organization_id,
            max_attempts=settings.job_max_attempts,
        )
        document.processing_status = "queued"
        await self._session.flush()

        await self._audit.record(
            action="document.uploaded",
            resource_type="document",
            resource_id=document.id,
            organization_id=context.organization_id,
            user_id=context.user_id,
            metadata={"filename": filename[:512], "file_size": len(data)},
        )
        return document

    async def list(
        self,
        context: AuthContext,
        *,
        status: str | None = None,
        document_type: str | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        return await self._documents.list(
            context.organization_id,
            status=status,
            document_type=document_type,
            search=search,
            limit=limit,
            offset=offset,
        )

    async def get(self, document_id: str, context: AuthContext) -> Document:
        document = await self._documents.get(document_id, context.organization_id)
        if document is None:
            raise NotFoundError("Document not found.")
        return document

    async def retry(self, document_id: str, context: AuthContext) -> Document:
        document = await self.get(document_id, context)
        if document.processing_status in {"queued", "processing"}:
            raise ConflictError("Document is already queued for processing.")

        await self._jobs.enqueue(
            JobType.PROCESS_DOCUMENT.value,
            {"document_id": document.id},
            document_id=document.id,
            organization_id=context.organization_id,
            max_attempts=settings.job_max_attempts,
        )
        document.processing_status = "queued"
        document.processing_error = None
        await self._session.flush()

        await self._audit.record(
            action="document.retried",
            resource_type="document",
            resource_id=document.id,
            organization_id=context.organization_id,
            user_id=context.user_id,
        )
        return document

    async def delete(self, document_id: str, context: AuthContext) -> None:
        document = await self.get(document_id, context)
        storage_key = document.storage_key
        await self._session.delete(document)
        await self._session.flush()

        # The file is removed after the row: a leftover file is recoverable,
        # a dangling row pointing at a deleted file is not.
        try:
            self._storage.delete(storage_key)
        except OSError:  # pragma: no cover - best effort cleanup
            logger.warning("Could not delete stored file %s", storage_key)

        await self._audit.record(
            action="document.deleted",
            resource_type="document",
            resource_id=document_id,
            organization_id=context.organization_id,
            user_id=context.user_id,
            metadata={"storage_key": storage_key},
        )

    async def read_file(self, document_id: str, context: AuthContext) -> tuple[Document, bytes]:
        document = await self.get(document_id, context)
        return document, self._storage.read(document.storage_key)


__all__ = ["DocumentService"]
