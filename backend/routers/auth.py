from fastapi import APIRouter
from fastapi import Depends
from sqlmodel import update
from sqlmodel.ext.asyncio.session import AsyncSession
from core.security import get_current_claims, get_current_user
from database.database import get_session
from models.users import User
from schemas.users import PushTokenCreate

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
)

@router.get("/whoami")
async def whoami(current_claims: dict = Depends(get_current_claims)):
    return current_claims

@router.get("/me")
async def me(user: User = Depends(get_current_user)):
    return user

# save this device's push token. the app calls this after login, once the user
# has allowed notifications
@router.post("/me/push-token", status_code=204)
async def save_push_token(
    payload: PushTokenCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    # a token belongs to a device, not a person. if someone else was logged in on this
    # phone before, they must stop getting notifications on it
    await session.exec(
        update(User).where(User.push_token == payload.token, User.id != user.id).values(push_token=None)
    )
    user.push_token = payload.token
    await session.commit()

# stop notifications. the app calls this before logging out
@router.delete("/me/push-token", status_code=204)
async def delete_push_token(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    user.push_token = None
    await session.commit()
