"""Data access for users, organizations and memberships."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models import Organization, OrganizationMembership, Role, User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_email(self, email: str) -> User | None:
        return await self._session.scalar(select(User).where(User.email == email.lower()))

    async def get(self, user_id: str) -> User | None:
        return await self._session.scalar(select(User).where(User.id == user_id))

    async def add(self, user: User) -> User:
        self._session.add(user)
        await self._session.flush()
        return user

    async def list_memberships(self, user_id: str) -> list[OrganizationMembership]:
        result = await self._session.scalars(
            select(OrganizationMembership)
            .options(
                selectinload(OrganizationMembership.organization),
                selectinload(OrganizationMembership.user),
            )
            .where(OrganizationMembership.user_id == user_id)
        )
        return list(result.all())

    async def get_membership(
        self, user_id: str, organization_id: str
    ) -> OrganizationMembership | None:
        return await self._session.scalar(
            select(OrganizationMembership)
            .options(
                selectinload(OrganizationMembership.organization),
                selectinload(OrganizationMembership.user),
            )
            .where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.organization_id == organization_id,
            )
        )

    async def list_members(self, organization_id: str) -> list[OrganizationMembership]:
        result = await self._session.scalars(
            select(OrganizationMembership)
            .options(selectinload(OrganizationMembership.user))
            .where(OrganizationMembership.organization_id == organization_id)
            .order_by(OrganizationMembership.created_at)
        )
        return list(result.all())

    async def add_member(
        self, organization_id: str, user_id: str, role: str
    ) -> OrganizationMembership:
        membership = OrganizationMembership(
            organization_id=organization_id, user_id=user_id, role=role
        )
        self._session.add(membership)
        await self._session.flush()
        return membership

    async def count_owners(self, organization_id: str) -> int:
        """How many owners the organization currently has.

        Used to guarantee an organization can never end up without one —
        demoting the last owner would lock every member-management route.
        """
        count = await self._session.scalar(
            select(func.count())
            .select_from(OrganizationMembership)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == Role.OWNER.value,
            )
        )
        return int(count or 0)

    async def create_organization(self, name: str, slug: str) -> Organization:
        organization = Organization(name=name, slug=slug)
        self._session.add(organization)
        await self._session.flush()
        return organization

    async def slug_exists(self, slug: str) -> bool:
        return await self._session.scalar(
            select(Organization.id).where(Organization.slug == slug)
        ) is not None


__all__ = ["UserRepository"]
