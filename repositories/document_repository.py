"""Tenant-scoped document data access.

Every public method requires ``organization_id``: isolation is enforced at the
repository boundary so a service cannot accidentally forget the filter.
"""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Document


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, document: Document) -> Document:
        self._session.add(document)
        await self._session.flush()
        return document

    async def get(self, document_id: str, organization_id: str) -> Document | None:
        return await self._session.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.organization_id == organization_id,
            )
        )

    async def list(
        self,
        organization_id: str,
        *,
        status: str | None = None,
        document_type: str | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        filters = [Document.organization_id == organization_id]
        if status:
            filters.append(Document.processing_status == status)
        if document_type:
            filters.append(Document.document_type == document_type)
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Document.original_filename.ilike(pattern),
                    Document.sha256_hash.ilike(pattern),
                )
            )

        total = await self._session.scalar(
            select(func.count()).select_from(Document).where(*filters)
        )
        result = await self._session.scalars(
            select(Document)
            .where(*filters)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.all()), int(total or 0)

    async def update_status(
        self, document: Document, status: str, *, error: str | None = None
    ) -> Document:
        document.processing_status = status
        document.processing_error = error
        await self._session.flush()
        return document

    async def find_by_sha256(
        self, organization_id: str, sha256_hash: str, *, exclude_id: str | None = None
    ) -> Document | None:
        query = select(Document).where(
            Document.organization_id == organization_id,
            Document.sha256_hash == sha256_hash,
        )
        if exclude_id:
            query = query.where(Document.id != exclude_id)
        return await self._session.scalar(query.limit(1))

    async def find_by_invoice_number(
        self, organization_id: str, invoice_number: str, *, exclude_id: str | None = None
    ) -> list[Document]:
        """Documents whose extracted invoice number matches (exact duplicates)."""
        from models import Invoice

        query = (
            select(Document)
            .join(Invoice, Invoice.document_id == Document.id)
            .where(
                Document.organization_id == organization_id,
                Invoice.invoice_number == invoice_number,
            )
        )
        if exclude_id:
            query = query.where(Document.id != exclude_id)
        return list((await self._session.scalars(query)).all())


__all__ = ["DocumentRepository"]
