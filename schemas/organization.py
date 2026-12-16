"""Organization and membership schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from models.enums import Role


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)


class OrganizationOut(BaseModel):
    id: str
    name: str
    slug: str
    subscription_plan: str
    role: str | None = None

    model_config = {"from_attributes": True}


class MemberOut(BaseModel):
    id: str
    user_id: str
    email: str
    full_name: str
    role: Role
    created_at: datetime

    model_config = {"from_attributes": True}


class MemberCreate(BaseModel):
    """Add an existing user to an organization (MVP: no invite emails)."""

    email: str = Field(max_length=255)
    role: Role = Role.ACCOUNTANT


class MemberRoleUpdate(BaseModel):
    role: Role


__all__ = [
    "OrganizationCreate",
    "OrganizationOut",
    "MemberOut",
    "MemberCreate",
    "MemberRoleUpdate",
]
