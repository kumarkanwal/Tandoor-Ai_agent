"""Staff authentication and authorization."""

import asyncio
import hashlib
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.models import AuditLog, StaffSession, StaffUser

hasher = PasswordHasher()
DUMMY = hasher.hash(secrets.token_urlsafe(32))
ACCESS_SECONDS = 900
REFRESH_SECONDS = 7 * 86400
_attempts = defaultdict(deque)
_lock = Lock()


@dataclass(frozen=True)
class Principal:
    id: int | None
    role: str
    branch_id: int | None
    name: str
    must_change_password: bool = False


def principal(user):
    return Principal(
        user.id, user.role, user.branch_id, user.name, user.must_change_password
    )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def csrf(request):
    if request.headers.get("x-requested-with") != "XMLHttpRequest":
        raise HTTPException(403, "X-Requested-With is required.")


def rate_limit(ip, now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        for key in list(_attempts):
            q = _attempts[key]
            while q and q[0] <= now - 900:
                q.popleft()
            if not q:
                del _attempts[key]
        q = _attempts[ip]
        if len(q) >= 30:
            raise HTTPException(
                429,
                "Too many login attempts. Try again later.",
                headers={"Retry-After": "900"},
            )
        q.append(now)


def audit(db, actor, action, entity, entity_id=None, details=None):
    db.add(
        AuditLog(
            staff_user_id=actor.id if actor else None,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            details=details or {},
        )
    )


def check_password_policy(password):
    if not 12 <= len(password) <= 128:
        raise HTTPException(422, "Password must contain 12–128 characters.")


async def hash_password(password):
    check_password_policy(password)
    return await asyncio.to_thread(hasher.hash, password)


async def verify_password(encoded, password):
    if len(password) > 128:
        return False
    try:
        return await asyncio.to_thread(hasher.verify, encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def cookies(response, access, refresh):
    for key, value, seconds in (
        ("__Host-tandoor-access", access, ACCESS_SECONDS),
        ("__Host-tandoor-refresh", refresh, REFRESH_SECONDS),
    ):
        response.set_cookie(
            key,
            value,
            max_age=seconds,
            httponly=True,
            secure=True,
            samesite="strict",
            path="/",
        )


def clear_cookies(response):
    for key in ("__Host-tandoor-access", "__Host-tandoor-refresh"):
        response.delete_cookie(
            key, path="/", secure=True, httponly=True, samesite="strict"
        )


def rotate(session, response):
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    now = datetime.now(UTC)
    session.access_hash = digest(access)
    session.refresh_hash = digest(refresh)
    session.access_expires = now + timedelta(seconds=ACCESS_SECONDS)
    cookies(response, access, refresh)


async def login(db, email, password, request, response):
    csrf(request)
    rate_limit(request.client.host if request.client else "unknown")
    user = await db.scalar(
        select(StaffUser)
        .where(StaffUser.email == email.strip().lower())
        .with_for_update()
    )
    now = datetime.now(UTC)
    valid = await verify_password(user.password_hash if user else DUMMY, password)
    if (
        not user
        or not user.is_active
        or (user.locked_until and user.locked_until > now)
    ):
        raise HTTPException(401, "Invalid credentials or account temporarily locked.")
    if not valid:
        if user.locked_until and user.locked_until <= now:
            user.failed_attempts = 0
        user.failed_attempts += 1
        if user.failed_attempts >= 5:
            user.locked_until = now + timedelta(minutes=15)
        audit(db, principal(user), "login_failed", "staff", user.id)
        await db.commit()
        raise HTTPException(401, "Invalid credentials or account temporarily locked.")
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = await hash_password(password)
    session = StaffSession(
        staff_user_id=user.id,
        access_hash="",
        refresh_hash="",
        access_expires=now,
        refresh_expires=now + timedelta(seconds=REFRESH_SECONDS),
    )
    rotate(session, response)
    db.add(session)
    audit(db, principal(user), "login", "staff", user.id)
    await db.commit()
    return public_user(user)


def public_user(user):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "branch_id": user.branch_id,
        "must_change_password": user.must_change_password,
    }


async def authenticate(db, request, *, allow_change=False, allow_key=False):
    key = request.headers.get("x-admin-key")
    configured = get_settings().admin_api_key
    if (
        allow_key
        and key
        and configured
        and secrets.compare_digest(key, configured.get_secret_value())
    ):
        return Principal(None, "owner", None, "API key")
    token = request.cookies.get("__Host-tandoor-access", "")
    if not token:
        raise HTTPException(401, "Staff login required.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        csrf(request)
    row = (
        await db.execute(
            select(StaffSession, StaffUser)
            .join(StaffUser, StaffUser.id == StaffSession.staff_user_id)
            .where(StaffSession.access_hash == digest(token))
        )
    ).first()
    if (
        not row
        or row[0].access_expires <= datetime.now(UTC)
        or row[0].refresh_expires <= datetime.now(UTC)
        or not row[1].is_active
    ):
        raise HTTPException(401, "Staff session expired.")
    if row[1].must_change_password and not allow_change:
        raise HTTPException(403, "Change your password before continuing.")
    return principal(row[1])


def authorize(actor, roles, branch=None):
    if actor.role not in roles:
        raise HTTPException(403, "Insufficient permissions.")
    if branch is not None and actor.branch_id is not None and actor.branch_id != branch:
        raise HTTPException(403, "This branch is outside your access.")
    if actor.role == "kitchen" and actor.branch_id is None:
        raise HTTPException(403, "Kitchen accounts require a branch.")


async def refresh(db, request, response):
    csrf(request)
    token = request.cookies.get("__Host-tandoor-refresh", "")
    row = await db.scalar(
        select(StaffSession)
        .where(StaffSession.refresh_hash == digest(token))
        .with_for_update()
    )
    user = await db.get(StaffUser, row.staff_user_id) if row else None
    if (
        not row
        or not user
        or not user.is_active
        or row.refresh_expires <= datetime.now(UTC)
    ):
        clear_cookies(response)
        raise HTTPException(401, "Staff session expired.")
    rotate(row, response)
    await db.commit()
    return public_user(user)


async def logout(db, request, response):
    csrf(request)
    token = request.cookies.get("__Host-tandoor-refresh", "")
    await db.execute(
        delete(StaffSession).where(StaffSession.refresh_hash == digest(token))
    )
    await db.commit()
    clear_cookies(response)
