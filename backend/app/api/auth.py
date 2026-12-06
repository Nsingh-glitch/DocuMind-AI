from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DatabaseSession
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import Organization, OrganizationMember, OrganizationRole, User
from app.schemas import TokenRead, UserCreate, UserLogin, UserRead, UserUpdate

router = APIRouter()


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(payload: UserCreate, db: DatabaseSession) -> User:
    user = User(
        email=str(payload.email).strip().lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        avatar_id=payload.avatar_id or "frog",
    )
    db.add(user)
    try:
        await db.flush()
        organization = Organization(
            name=f"{user.full_name[:180]}'s workspace",
            slug=f"user-{user.id.hex}",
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
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
    await db.refresh(user)
    return user


@router.post("/login", response_model=TokenRead)
async def login(payload: UserLogin, db: DatabaseSession) -> TokenRead:
    user = await db.scalar(
        select(User).where(
            User.email == str(payload.email).strip().lower(),
            User.is_active.is_(True),
        )
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenRead(
        access_token=create_access_token(user.id),
        avatar_id=user.avatar_id,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserRead)
async def get_me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserRead)
async def update_me(
    payload: UserUpdate,
    user: CurrentUser,
    db: DatabaseSession,
) -> User:
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.avatar_id is not None:
        user.avatar_id = payload.avatar_id
    await db.commit()
    await db.refresh(user)
    return user
