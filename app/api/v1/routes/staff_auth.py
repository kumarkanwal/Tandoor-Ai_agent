from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.database import get_session
from app.models import StaffSession, StaffUser
from app.services import staff_auth as auth

router = APIRouter(prefix="/auth", tags=["staff authentication"])
DB = Annotated[AsyncSession, Depends(get_session)]


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


@router.post("/login")
async def login(body: Login, request: Request, response: Response, db: DB):
    return await auth.login(db, body.email, body.password, request, response)


@router.post("/refresh")
async def refresh(request: Request, response: Response, db: DB):
    return await auth.refresh(db, request, response)


@router.post("/logout")
async def logout(request: Request, response: Response, db: DB):
    await auth.logout(db, request, response)
    return {"ok": True}


@router.get("/me")
async def me(request: Request, db: DB):
    actor = await auth.authenticate(db, request, allow_change=True)
    return auth.public_user(await db.get(StaffUser, actor.id))


@router.post("/change-password")
async def change_password(
    body: PasswordChange, request: Request, db: DB, response: Response
):
    actor = await auth.authenticate(db, request, allow_change=True)
    user = await db.scalar(
        select(StaffUser).where(StaffUser.id == actor.id).with_for_update()
    )
    if not await auth.verify_password(user.password_hash, body.current_password):
        raise HTTPException(400, "Current password is incorrect.")
    user.password_hash = await auth.hash_password(body.new_password)
    user.must_change_password = False
    user.failed_attempts = 0
    user.locked_until = None
    await db.execute(delete(StaffSession).where(StaffSession.staff_user_id == user.id))
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    session = StaffSession(
        staff_user_id=user.id,
        access_hash="",
        refresh_hash="",
        access_expires=now,
        refresh_expires=now + timedelta(seconds=auth.REFRESH_SECONDS),
    )
    auth.rotate(session, response)
    db.add(session)
    auth.audit(db, actor, "change_password", "staff", user.id)
    await db.commit()
    return auth.public_user(user)
