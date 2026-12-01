"""Authentication and user profile routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.credits import CreditAccount
from app.models.user import User
from app.models.user_settings import UserSettings
from app.schemas.auth import (
    LoginRequest,
    PasswordChange,
    ProfileOut,
    ProfileUpdate,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.services import limits
from app.services.credits import get_account
from app.config import get_settings
from app.services.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/v1", tags=["Authentication"])

# Abuse limits (per client IP, and per IP + email for failed logins).
LOGIN_FAILS_PER_EMAIL = 10      # per 15 minutes
LOGIN_ATTEMPTS_PER_IP = 60      # per 15 minutes
REGISTRATIONS_PER_IP = 10       # per hour
LOGIN_WINDOW = 15 * 60
REGISTER_WINDOW = 60 * 60


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _too_many(minutes: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Too many attempts. Please wait up to {minutes} minutes and try again.",
    )


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_user(payload: RegisterRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Create an account. New users start with zero credits."""
    if await limits.hit(f"register:{_ip(request)}", REGISTRATIONS_PER_IP, REGISTER_WINDOW):
        raise _too_many(60)
    email = payload.email.strip().lower()
    existing = await db.execute(select(User.id).where(User.email == email))
    if existing.first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")

    user = User(full_name=payload.full_name, email=email, password_hash=hash_password(payload.password))
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    db.add(UserSettings(user_id=user.id))
    db.add(CreditAccount(user_id=user.id, available=0, reserved=0, lifetime_earned=0, lifetime_spent=0))
    await db.commit()
    await db.refresh(user)
    return TokenResponse(access_token=create_access_token(user.id, user.email), user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=TokenResponse)
async def login_user(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    email = payload.email.strip().lower()
    ip = _ip(request)
    fail_key = f"login-fail:{ip}:{email}"
    if await limits.hit(f"login:{ip}", LOGIN_ATTEMPTS_PER_IP, LOGIN_WINDOW):
        raise _too_many(15)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        if await limits.hit(fail_key, LOGIN_FAILS_PER_EMAIL, LOGIN_WINDOW):
            raise _too_many(15)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password.")
    await limits.clear(fail_key, LOGIN_WINDOW)
    return TokenResponse(access_token=create_access_token(user.id, user.email), user=UserOut.model_validate(user))


async def _profile(db: AsyncSession, user: User) -> ProfileOut:
    account = await get_account(db, user.id)
    return ProfileOut(
        **UserOut.model_validate(user).model_dump(),
        available_credits=account.available,
        reserved_credits=account.reserved,
        lifetime_earned=account.lifetime_earned,
        lifetime_spent=account.lifetime_spent,
        unlock_threshold=get_settings().borrow_unlock_threshold,
    )


@router.get("/users/me", response_model=ProfileOut)
async def get_me(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """The signed-in user's profile, including credits and unlock status."""
    profile = await _profile(db, current_user)
    await db.commit()
    return profile


@router.patch("/users/me", response_model=ProfileOut)
async def update_me(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    current_user.full_name = payload.full_name
    await db.commit()
    await db.refresh(current_user)
    return await _profile(db, current_user)


@router.post("/users/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: PasswordChange,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    current_user.password_hash = hash_password(payload.new_password)
    await db.commit()
