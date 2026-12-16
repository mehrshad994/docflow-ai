"""Registration, login and token refresh."""

import re
import secrets
import unicodedata

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions import ConflictError, UnauthorizedError
from core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from models import OrganizationMembership, Role, User
from repositories import UserRepository
from services.audit_service import AuditService


def slugify(value: str) -> str:
    """URL-safe slug; ASCII only, so non-Latin names still produce a valid slug."""
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()
    return normalized or "org"


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._users = UserRepository(session)
        self._audit = AuditService(session)

    async def register(
        self, *, email: str, password: str, full_name: str, organization_name: str
    ) -> tuple[User, OrganizationMembership]:
        email = email.strip().lower()
        if await self._users.get_by_email(email):
            raise ConflictError("An account with this email already exists.")

        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name=full_name.strip(),
            is_active=True,
        )
        await self._users.add(user)

        slug = await self._unique_slug(organization_name)
        organization = await self._users.create_organization(organization_name.strip(), slug)
        membership = await self._users.add_member(
            organization.id, user.id, Role.OWNER.value
        )

        await self._audit.record(
            action="user.registered",
            resource_type="user",
            resource_id=user.id,
            organization_id=organization.id,
            user_id=user.id,
            metadata={"email": email},
        )
        return user, membership

    async def login(self, *, email: str, password: str) -> User:
        user = await self._users.get_by_email(email.strip().lower())
        if user is None or not user.is_active:
            # Same message for both cases so the endpoint cannot be used to
            # enumerate registered email addresses.
            raise UnauthorizedError("Invalid email or password.")
        if not verify_password(password, user.password_hash):
            raise UnauthorizedError("Invalid email or password.")

        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
            await self._session.flush()
        return user

    async def refresh(self, *, refresh_token: str) -> tuple[str, str]:
        payload = decode_token(refresh_token, expected_type="refresh")
        user = await self._users.get(str(payload.get("sub", "")))
        if user is None or not user.is_active:
            raise UnauthorizedError("Invalid refresh token.")
        return await self.issue_tokens_for_user(user)

    async def issue_tokens_for_user(
        self, user: User, organization_id: str | None = None
    ) -> tuple[str, str]:
        """Build a token pair, scoping the access token to one organization.

        Callers may pass the organization explicitly (registration); otherwise
        the caller's first membership is used so the token always carries a
        tenant claim the backend can verify.
        """
        resolved_org = organization_id
        if resolved_org is None:
            memberships = await self._users.list_memberships(user.id)
            resolved_org = memberships[0].organization_id if memberships else None
        return (
            create_access_token(user.id, organization_id=resolved_org),
            create_refresh_token(user.id),
        )

    async def _unique_slug(self, name: str) -> str:
        base = slugify(name)
        slug = base
        counter = 1
        while await self._users.slug_exists(slug):
            suffix = secrets.token_hex(3) if counter == 1 else str(counter)
            slug = f"{base}-{suffix}"
            counter += 1
        return slug


__all__ = ["AuthService", "slugify"]
