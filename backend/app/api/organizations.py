import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    CurrentUser,
    DatabaseSession,
    OrganizationAdmin,
)
from app.db.models import Organization, OrganizationMember, OrganizationRole
from app.schemas import (
    OrganizationCreate,
    OrganizationMembershipRead,
    OrganizationRead,
    OrganizationUpdate,
)

router = APIRouter()


def _organization_slug(name: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", name.lower())).strip("-")[:100] or "workspace"


@router.post("", response_model=OrganizationRead, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    db: DatabaseSession,
    user: CurrentUser,
) -> Organization:
    organization = Organization(
        name=payload.name.strip(),
        slug=_organization_slug(payload.slug or payload.name),
    )
    db.add(organization)
    await db.flush()
    db.add(
        OrganizationMember(
            organization_id=organization.id,
            user_id=user.id,
            role=OrganizationRole.OWNER,
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this slug already exists",
        ) from exc
    await db.refresh(organization)
    return organization


@router.get("", response_model=list[OrganizationMembershipRead])
async def list_organizations(db: DatabaseSession, user: CurrentUser):
    result = await db.execute(
        select(Organization, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == user.id, Organization.is_active.is_(True))
        .order_by(Organization.name)
    )
    return [
        OrganizationMembershipRead(organization=organization, role=role)
        for organization, role in result.all()
    ]


@router.get("/{organization_id}", response_model=OrganizationRead)
async def get_organization(
    organization_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
) -> Organization:
    result = await db.execute(
        select(Organization)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(
            Organization.id == organization_id,
            OrganizationMember.user_id == user.id,
            Organization.is_active.is_(True),
        )
    )
    organization = result.scalar_one_or_none()
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization


@router.patch("/{organization_id}", response_model=OrganizationRead)
async def update_organization(
    organization_id: UUID,
    payload: OrganizationUpdate,
    db: DatabaseSession,
    membership: OrganizationAdmin,
) -> Organization:
    if membership.organization_id != organization_id:
        raise HTTPException(status_code=403, detail="Organization header does not match the requested organization")
    organization = await db.get(Organization, organization_id)
    if organization is None or not organization.is_active:
        raise HTTPException(status_code=404, detail="Organization not found")
    if payload.name is not None:
        organization.name = payload.name.strip()
    await db.commit()
    await db.refresh(organization)
    return organization
