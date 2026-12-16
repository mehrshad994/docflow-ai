"""Role based access control.

Permissions are checked on the server side only: hiding a button in the UI is
never treated as authorization.
"""

from models.enums import Role

# --- Permission identifiers -------------------------------------------------
DOCUMENT_READ = "document:read"
DOCUMENT_WRITE = "document:write"
DOCUMENT_DELETE = "document:delete"
EXTRACTION_EDIT = "extraction:edit"
APPROVAL_DECIDE = "approval:decide"
AUDIT_READ = "audit:read"
MEMBER_MANAGE = "member:manage"
SETTINGS_MANAGE = "settings:manage"

ALL_PERMISSIONS = frozenset(
    {
        DOCUMENT_READ,
        DOCUMENT_WRITE,
        DOCUMENT_DELETE,
        EXTRACTION_EDIT,
        APPROVAL_DECIDE,
        AUDIT_READ,
        MEMBER_MANAGE,
        SETTINGS_MANAGE,
    }
)

_ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.OWNER: ALL_PERMISSIONS,
    Role.ADMIN: ALL_PERMISSIONS,
    Role.FINANCE_MANAGER: frozenset(
        {
            DOCUMENT_READ,
            DOCUMENT_WRITE,
            DOCUMENT_DELETE,
            EXTRACTION_EDIT,
            APPROVAL_DECIDE,
            AUDIT_READ,
            MEMBER_MANAGE,
        }
    ),
    # Accountants prepare documents but never approve their own work.
    Role.ACCOUNTANT: frozenset({DOCUMENT_READ, DOCUMENT_WRITE, EXTRACTION_EDIT, AUDIT_READ}),
    # Reviewers only look at documents and decide approvals.
    Role.REVIEWER: frozenset({DOCUMENT_READ, EXTRACTION_EDIT, APPROVAL_DECIDE, AUDIT_READ}),
    Role.VIEWER: frozenset({DOCUMENT_READ}),
}


def permissions_for(role: Role | str) -> frozenset[str]:
    role_enum = role if isinstance(role, Role) else Role(role)
    return _ROLE_PERMISSIONS.get(role_enum, frozenset())


def has_permission(role: Role | str, permission: str) -> bool:
    return permission in permissions_for(role)


__all__ = [
    "ALL_PERMISSIONS",
    "APPROVAL_DECIDE",
    "AUDIT_READ",
    "DOCUMENT_DELETE",
    "DOCUMENT_READ",
    "DOCUMENT_WRITE",
    "EXTRACTION_EDIT",
    "MEMBER_MANAGE",
    "SETTINGS_MANAGE",
    "has_permission",
    "permissions_for",
]
