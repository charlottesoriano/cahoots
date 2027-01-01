from fastapi import APIRouter
from fastapi import Depends
from sqlmodel import func, select, update
from sqlmodel.ext.asyncio.session import AsyncSession
from core.security import get_current_claims, get_current_user
from database.database import get_session
from models.users import User
from schemas.users import PushTokenCreate

# any fixed number works, as long as no other lock uses it
PUSH_TOKEN_LOCK = 8001

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
)

@router.get("/whoami", summary="Show what's in my token")
async def whoami(current_claims: dict = Depends(get_current_claims)):
    """The claims inside the session token. Useful for checking that a token works: unlike `/auth/me`,
    it doesn't need the user to be in the database.
    """
    return current_claims

@router.get("/me", summary="Get my profile")
async def me(user: User = Depends(get_current_user)):
    return user

@router.post("/me/push-token", status_code=204, summary="Turn on notifications for this phone")
async def save_push_token(
    payload: PushTokenCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Call this after login, once the user has allowed notifications.

    Each user has one phone: a new token replaces the old one. If someone else used this phone
    before, they stop getting notifications on it.
    """
    # one at a time, until the commit. otherwise two people saving the same token together
    # could both keep it, and get each other's notifications
    await session.exec(select(func.pg_advisory_xact_lock(PUSH_TOKEN_LOCK)))
    # a token belongs to a device, not a person. if someone else was logged in on this
    # phone before, they must stop getting notifications on it
    await session.exec(
        update(User).where(User.push_token == payload.token, User.id != user.id).values(push_token=None)
    )
    user.push_token = payload.token
    await session.commit()

@router.delete("/me/push-token", status_code=204, summary="Turn off notifications")
async def delete_push_token(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Call this before logging out."""
    user.push_token = None
    await session.commit()
