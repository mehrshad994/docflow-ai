"""Authentication / tenancy dependencies shared by every protected route."""

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core import rbac
from core.exceptions import ForbiddenError, NotFoundError, UnauthorizedError
from core.security import decode_token
from db.session import get_session
from models import Organization, OrganizationMembership, Role, User

_AUTH_HEADER = "authorization"


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing bearer token.")
    return authorization.split(" ", 1)[1].strip()


async def get_token_payload(
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Decode the access token without touching the database."""
    return decode_token(_bearer_token(authorization))


async def get_current_user(
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: Annotated[dict[str, Any], Depends(get_token_payload)],
) -> User:
    user_id = payload.get("sub")
    if not user_id:
        raise UnauthorizedError("Token has no subject.")

    user = await session.scalar(
        select(User).where(User.id == user_id, User.is_active.is_(True))
    )
    if user is None:
        raise UnauthorizedError("User no longer exists or is disabled.")
    return user


@dataclass(frozen=True)
class AuthContext:
    """Everything a service needs to enforce tenant isolation and RBAC."""

    user: User
    organization: Organization
    membership: OrganizationMembership

    @property
    def role(self) -> Role:
        return Role(self.membership.role)

    @property
    def organization_id(self) -> str:
        return self.organization.id

    @property
    def user_id(self) -> str:
        return self.user.id

    def require(self, permission: str) -> None:
        if not rbac.has_permission(self.role, permission):
            raise ForbiddenError(
                f"Role '{self.role.value}' does not have the '{permission}' permission."
            )


async def get_auth_context(
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(get_current_user)],
    payload: Annotated[dict[str, Any], Depends(get_token_payload)],
    organization_id: Annotated[str | None, Header(alias="X-Organization-Id")] = None,
) -> AuthContext:
    """Resolve the active organization and the caller's membership in it.

    Order of preference: explicit header, organization claim in the token, then
    the caller's first membership. In every case the membership row must exist,
    so a stale or forged organization claim can never grant access by itself.
    """
    claim = organization_id or payload.get("org")

    query = (
        select(OrganizationMembership)
        .options(
            selectinload(OrganizationMembership.organization),
            selectinload(OrganizationMembership.user),
        )
        .where(OrganizationMembership.user_id == user.id)
    )
    if claim:
        query = query.where(OrganizationMembership.organization_id == str(claim))

    memberships = list((await session.scalars(query)).all())
    if not memberships and claim:
        # Claim pointed at an organization the user no longer belongs to:
        # retry without the claim instead of failing outright.
        memberships = list(
            (
                await session.scalars(
                    select(OrganizationMembership)
                    .options(
                        selectinload(OrganizationMembership.organization),
                        selectinload(OrganizationMembership.user),
                    )
                    .where(OrganizationMembership.user_id == user.id)
                )
            ).all()
        )
    if not memberships:
        raise NotFoundError("You are not a member of any organization.")

    membership = memberships[0]
    return AuthContext(
        user=membership.user,
        organization=membership.organization,
        membership=membership,
    )


def require(permission: str):
    """Route dependency factory: ``Depends(require(rbac.DOCUMENT_WRITE))``."""

    async def _dependency(
        context: Annotated[AuthContext, Depends(get_auth_context)],
    ) -> AuthContext:
        context.require(permission)
        return context

    return _dependency


SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
AuthDep = Annotated[AuthContext, Depends(get_auth_context)]

__all__ = [
    "AuthContext",
    "AuthDep",
    "CurrentUser",
    "SessionDep",
    "get_auth_context",
    "get_current_user",
    "get_token_payload",
    "require",
]
