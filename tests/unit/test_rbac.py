"""Permission matrix: who may do what."""

import pytest

from core import rbac
from core.deps import AuthContext
from core.exceptions import ForbiddenError
from models import Organization, OrganizationMembership, Role, User


def _context(role: Role) -> AuthContext:
    return AuthContext(
        user=User(id="u1", email="a@b.c", password_hash="x", full_name="T"),
        organization=Organization(id="o1", name="Acme", slug="acme"),
        membership=OrganizationMembership(
            id="m1", organization_id="o1", user_id="u1", role=role.value
        ),
    )


def test_owner_has_every_permission():
    for permission in rbac.ALL_PERMISSIONS:
        assert rbac.has_permission(Role.OWNER, permission)


def test_viewer_is_read_only():
    context = _context(Role.VIEWER)
    context.require(rbac.DOCUMENT_READ)

    for denied in (
        rbac.DOCUMENT_WRITE,
        rbac.DOCUMENT_DELETE,
        rbac.EXTRACTION_EDIT,
        rbac.APPROVAL_DECIDE,
        rbac.MEMBER_MANAGE,
    ):
        with pytest.raises(ForbiddenError):
            context.require(denied)


def test_accountant_cannot_approve():
    with pytest.raises(ForbiddenError):
        _context(Role.ACCOUNTANT).require(rbac.APPROVAL_DECIDE)


def test_accountant_can_upload_and_edit():
    context = _context(Role.ACCOUNTANT)
    context.require(rbac.DOCUMENT_WRITE)
    context.require(rbac.EXTRACTION_EDIT)


def test_reviewer_cannot_upload_but_can_decide():
    context = _context(Role.REVIEWER)
    context.require(rbac.APPROVAL_DECIDE)

    with pytest.raises(ForbiddenError):
        context.require(rbac.DOCUMENT_WRITE)


def test_finance_manager_can_manage_members_but_not_settings():
    context = _context(Role.FINANCE_MANAGER)
    context.require(rbac.MEMBER_MANAGE)

    with pytest.raises(ForbiddenError):
        context.require(rbac.SETTINGS_MANAGE)


def test_permissions_for_accepts_a_string_role():
    assert rbac.has_permission("viewer", rbac.DOCUMENT_READ) is True
