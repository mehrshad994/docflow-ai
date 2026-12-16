"""Authentication endpoints."""

from fastapi import APIRouter, status

from core.config import settings
from core.deps import AuthDep, SessionDep
from schemas import LoginIn, MeOut, RefreshIn, RegisterIn, TokenOut
from services import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _token_response(access_token: str, refresh_token: str) -> TokenOut:
    return TokenOut(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterIn, session: SessionDep) -> TokenOut:
    """Create the first user together with their organization (owner role)."""
    service = AuthService(session)
    user, membership = await service.register(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        organization_name=payload.organization_name,
    )
    access, refresh = await service.issue_tokens_for_user(
        user, membership.organization_id
    )
    return _token_response(access, refresh)


@router.post("/login", response_model=TokenOut)
async def login(payload: LoginIn, session: SessionDep) -> TokenOut:
    service = AuthService(session)
    user = await service.login(email=payload.email, password=payload.password)
    access, refresh = await service.issue_tokens_for_user(user)
    return _token_response(access, refresh)


@router.post("/refresh", response_model=TokenOut)
async def refresh(payload: RefreshIn, session: SessionDep) -> TokenOut:
    service = AuthService(session)
    access, refresh_token = await service.refresh(refresh_token=payload.refresh_token)
    return _token_response(access, refresh_token)


@router.get("/me", response_model=MeOut)
async def me(context: AuthDep) -> MeOut:
    from core.rbac import permissions_for

    return MeOut(
        id=context.user.id,
        email=context.user.email,
        full_name=context.user.full_name,
        is_active=context.user.is_active,
        organization_id=context.organization.id,
        organization_name=context.organization.name,
        role=context.role.value,
        permissions=sorted(permissions_for(context.role)),
    )


__all__ = ["router"]
