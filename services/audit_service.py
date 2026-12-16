"""Append-only audit trail.

Every state change that matters (upload, edit, approve, reject, delete) goes
through this service so the trail cannot be silently skipped.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from models import AuditLog


class AuditService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        *,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        organization_id: str | None = None,
        user_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            organization_id=organization_id,
            user_id=user_id,
            metadata_json=metadata or {},
            created_at=datetime.now(UTC),
        )
        self._session.add(entry)
        await self._session.flush()
        return entry

    async def list_for_document(
        self, document_id: str, organization_id: str, *, limit: int = 100
    ) -> list[AuditLog]:
        from sqlalchemy import select

        result = await self._session.scalars(
            select(AuditLog)
            .where(
                AuditLog.resource_type == "document",
                AuditLog.resource_id == document_id,
                AuditLog.organization_id == organization_id,
            )
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
        return list(result.all())

    async def list_for_organization(
        self, organization_id: str, *, limit: int = 50
    ) -> list[AuditLog]:
        from sqlalchemy import select

        result = await self._session.scalars(
            select(AuditLog)
            .where(AuditLog.organization_id == organization_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
        return list(result.all())


__all__ = ["AuditService"]
