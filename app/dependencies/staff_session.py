from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.database import get_session
from app.services import staff_auth as auth

DB = Annotated[AsyncSession, Depends(get_session)]


async def staff(request: Request, db: DB):
    return await auth.authenticate(db, request)


async def legacy_admin(request: Request, db: DB):
    actor = await auth.authenticate(db, request, allow_key=True)
    # Legacy endpoints have no branch filters. Scoped staff use the panel endpoints.
    auth.authorize(actor, {"owner", "manager"})
    if actor.branch_id is not None:
        from fastapi import HTTPException

        raise HTTPException(403, "Use the branch-scoped panel endpoints.")
    yield actor
    if request.method in {"POST","PATCH","PUT","DELETE"}:
        auth.audit(db,actor,request.method,"legacy_admin",request.url.path)
        await db.commit()


Staff = Annotated[auth.Principal, Depends(staff)]
