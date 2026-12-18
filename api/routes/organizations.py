"""Organization and membership management."""

from fastapi import APIRouter, status

from core import rbac
from core.deps import AuthDep, SessionDep
from core.exceptions import ConflictError, ForbiddenError, NotFoundError
from models import Role
from repositories import UserRepository
from schemas import (
    MemberCreate,
    MemberOut,
    MemberRoleUpdate,
    OrganizationCreate,
    OrganizationOut,
)
from services import AuditService, AuthService

router = APIRouter(prefix="/organizations", tags=["Organizations"])


def _member_out(membership) -> MemberOut:
    return MemberOut(
        id=membership.id,
        user_id=membership.user_id,
        email=membership.user.email,
        full_name=membership.user.full_name,
        role=Role(membership.role),
        created_at=membership.created_at,
    )


@router.get("", response_model=list[OrganizationOut])
async def list_organizations(session: SessionDep, context: AuthDep) -> list[OrganizationOut]:
    users = UserRepository(session)
    memberships = await users.list_memberships(context.user_id)
    return [
        OrganizationOut(
            id=m.organization_id,
            name=m.organization.name,
            slug=m.organization.slug,
            subscription_plan=m.organization.subscription_plan,
            role=m.role,
        )
        for m in memberships
    ]


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate, session: SessionDep, context: AuthDep
) -> OrganizationOut:
    """Create an extra organization; the caller becomes its owner."""
    service = AuthService(session)
    slug = await service._unique_slug(payload.name)  # noqa: SLF001
    users = UserRepository(session)
    organization = await users.create_organization(payload.name.strip(), slug)
    await users.add_member(organization.id, context.user_id, Role.OWNER.value)
    await AuditService(session).record(
        action="organization.created",
        resource_type="organization",
        resource_id=organization.id,
        organization_id=organization.id,
        user_id=context.user_id,
        metadata={"name": organization.name},
    )
    return OrganizationOut(
        id=organization.id,
        name=organization.name,
        slug=organization.slug,
        subscription_plan=organization.subscription_plan,
        role=Role.OWNER.value,
    )


@router.get("/members", response_model=list[MemberOut])
async def list_members(session: SessionDep, context: AuthDep) -> list[MemberOut]:
    context.require(rbac.MEMBER_MANAGE)
    users = UserRepository(session)
    return [_member_out(m) for m in await users.list_members(context.organization_id)]


@router.post("/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def add_member(
    payload: MemberCreate, session: SessionDep, context: AuthDep
) -> MemberOut:
    context.require(rbac.MEMBER_MANAGE)
    users = UserRepository(session)

    target = await users.get_by_email(payload.email)
    if target is None:
        raise NotFoundError("No account exists with that email address.")
    existing = await users.get_membership(target.id, context.organization_id)
    if existing is not None:
        raise ConflictError("That user is already a member of this organization.")

    membership = await users.add_member(
        context.organization_id, target.id, payload.role.value
    )
    membership.user = target
    await AuditService(session).record(
        action="member.added",
        resource_type="membership",
        resource_id=membership.id,
        organization_id=context.organization_id,
        user_id=context.user_id,
        metadata={"email": target.email, "role": payload.role.value},
    )
    return _member_out(membership)


@router.patch("/members/{user_id}", response_model=MemberOut)
async def update_member_role(
    user_id: str,
    payload: MemberRoleUpdate,
    session: SessionDep,
    context: AuthDep,
) -> MemberOut:
    context.require(rbac.MEMBER_MANAGE)
    users = UserRepository(session)
    membership = await users.get_membership(user_id, context.organization_id)
    if membership is None:
        raise NotFoundError("Member not found in this organization.")

    if (
        membership.role == Role.OWNER.value
        and context.role != Role.OWNER
        and payload.role != Role.OWNER
    ):
        raise ForbiddenError("Only an owner can change another owner's role.")

    # An organization must always keep at least one owner: demoting the last
    # one (typically an owner demoting themselves) would strip
    # member:manage from everyone and permanently lock the members page.
    if (
        membership.role == Role.OWNER.value
        and payload.role != Role.OWNER.value
        and await users.count_owners(context.organization_id) <= 1
    ):
        raise ForbiddenError(
            "This is the last owner of the organization. Promote another "
            "member to owner before changing this role."
        )

    previous = membership.role
    membership.role = payload.role.value
    await session.flush()
    await AuditService(session).record(
        action="member.role_changed",
        resource_type="membership",
        resource_id=membership.id,
        organization_id=context.organization_id,
        user_id=context.user_id,
        metadata={"previous_role": previous, "new_role": payload.role.value},
    )
    return _member_out(membership)


__all__ = ["router"]
