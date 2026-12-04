from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.models import Organization, OrganizationMember, OrganizationRole, User
from app.db.session import get_db

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    db: DatabaseSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise unauthorized

    user = await db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_current_membership(
    db: DatabaseSession,
    user: CurrentUser,
    tenant_id: Annotated[UUID, Header(alias="X-Organization-Id")],
) -> OrganizationMember:
    membership = await db.scalar(
        select(OrganizationMember)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.organization_id == tenant_id,
            OrganizationMember.user_id == user.id,
            Organization.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization",
        )
    return membership


CurrentMembership = Annotated[OrganizationMember, Depends(get_current_membership)]


async def require_organization_admin(membership: CurrentMembership) -> OrganizationMember:
    if membership.role not in {OrganizationRole.OWNER, OrganizationRole.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator role required",
        )
    return membership


OrganizationAdmin = Annotated[OrganizationMember, Depends(require_organization_admin)]
