"""Cached business settings, with environment defaults."""

from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select

from app.models import BusinessSetting

VALUES = {}
NUMERIC = {
    "GST_RATE",
    "DELIVERY_FEE_PKR",
    "FREE_DELIVERY_THRESHOLD_PKR",
    "DELIVERY_MIN_ORDER_PKR",
}
GREETING = "Assalam-o-Alaikum! Welcome to Urban Tandoor & Grill 🔥 Aaj kya khana pasand karenge? Something spicy, rice, ya hamari famous dishes?"


async def refresh(db):
    global VALUES
    VALUES = {r.key: r.value for r in await db.scalars(select(BusinessSetting))}


def validate(key, value):
    if key in NUMERIC:
        try:
            n = Decimal(value)
        except InvalidOperation as exc:
            raise HTTPException(422, "Invalid number.") from exc
        if not n.is_finite() or n < 0 or (key == "GST_RATE" and n > 1):
            raise HTTPException(422, "Invalid setting value.")
    elif key != "GREETING" and not (
        key.startswith("BRANCH_PHONE_") and key[13:].isdigit()
    ):
        raise HTTPException(422, "Unknown setting.")
    if not value or len(value) > 2000:
        raise HTTPException(422, "Invalid setting value.")


def effective(settings):
    return SimpleNamespace(
        **{
            name.lower(): Decimal(
                VALUES.get(name, str(getattr(settings, name.lower())))
            )
            for name in NUMERIC
        }
    )


def greeting():
    return VALUES.get("GREETING", GREETING)
