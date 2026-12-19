"""Create the first owner from OWNER_EMAIL and OWNER_PASSWORD."""

import asyncio

from sqlalchemy import select

from app.core.config import get_settings
from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import StaffUser
from app.services import staff_auth as auth


async def main():
    config = get_settings()
    if not config.owner_email or not config.owner_password:
        raise SystemExit("Set OWNER_EMAIL and OWNER_PASSWORD in the environment.")
    email = config.owner_email.strip().lower()
    if "@" not in email or len(email) > 254:
        raise SystemExit("Invalid owner email.")
    try:
        async with get_session_factory()() as db:
            if await db.scalar(select(StaffUser.id).where(StaffUser.role == "owner",StaffUser.is_active.is_(True))):
                raise SystemExit("An owner already exists.")
            user = StaffUser(
                name="Owner",
                email=email,
                password_hash=await auth.hash_password(
                    config.owner_password.get_secret_value()
                ),
                role="owner",
            )
            db.add(user)
            await db.flush()
            auth.audit(db, None, "create_owner", "staff", user.id)
            await db.commit()
            print("Owner created. Password change is required at first login.")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
