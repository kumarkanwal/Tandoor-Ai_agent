"""Keep monetary amounts in cards, with explicit exceptions for price questions."""

import re
from decimal import Decimal

from sqlalchemy import select

from app.ai.agent import AgentResult
from app.models import MenuAlias, MenuItem
from app.services import cart_edits, menu_cache


def money(amount):
    value = Decimal(str(amount))
    return f"Rs {value:,.0f}" if value == int(value) else f"Rs {value:,.2f}"


def price_subject(text):
    text = text.strip().rstrip("?.! ").strip()
    for pattern in (
        r"(.+?)\s+(?:kitne|kitni|kitna)\s+(?:ki|ka|ke)(?:\s+(?:hai|hain|ha))?",
        r"(.+?)\s+(?:ki|ka)\s+price\s+(?:kya|kitni)(?:\s+(?:hai|ha))?",
        r"how much (?:is|are|does) (.+?)(?: cost)?",
        r"what(?:'s| is) (?:the )?(?:price|cost) of (.+)",
        r"(?:price|cost) of (.+)",
    ):
        if match := re.fullmatch(pattern, text, re.IGNORECASE):
            subject = match[1].strip()
            subject = re.sub(r"^the\s+", "", subject, flags=re.IGNORECASE)
            if not re.search(
                r"\b(cart|order|total|bill|delivery)\b", subject, re.IGNORECASE
            ):
                return subject
    return None


def contains_money(text):
    return bool(
        re.search(
            r"\b(?:rs\.?|pkr|rupees?)\s*\d|\d[\d,.]*\s*(?:rupees?|pkr|rs)\b"
            r"|[₨₹$]\s*\d|\b(?:subtotal|total|price|costs?|priced at)\s*(?:is|:|=)?\s*\d"
            r"|\d[\d,.]*/-",
            text,
            re.IGNORECASE,
        )
    )


def message_without_money(text, language):
    if not contains_money(text):
        return text
    return (
        "You can see prices on the dish cards and in your cart."
        if language == "en"
        else "Prices dish cards aur cart mein dekh sakte hain."
    )


async def price_answer(ctx, subject):
    if menu_cache.snapshot:
        items = menu_cache.snapshot.items
        aliases = menu_cache.snapshot.aliases
    else:
        items = list(
            await ctx.db.scalars(select(MenuItem).where(MenuItem.is_active.is_(True)))
        )
        aliases = [
            (a.menu_code, a.phrase) for a in await ctx.db.scalars(select(MenuAlias))
        ]
    by_code = {item.menu_code: item for item in items}
    names = {item.menu_code: item.name for item in items}
    matches = cart_edits.matches(subject.casefold(), names, aliases)
    en = ctx.session.language == "en"
    if not matches:
        return AgentResult(
            "Which dish do you mean?" if en else "Kaunsa dish? Naam bata dein."
        )
    if len(matches) > 8:
        return AgentResult(
            "Please specify the dish." if en else "Dish ka poora naam bata dein."
        )
    answers = [
        f"{by_code[c].name} · {money(by_code[c].price_pkr)}"
        for c in matches
        if by_code[c].price_pkr is not None
    ]
    if not answers:
        return AgentResult(
            "Price is unavailable." if en else "Price filhal available nahi hai."
        )
    return AgentResult("\n".join(answers))


def delivery_minimum_message(minimum, language):
    amount = money(minimum)
    return (
        f"Delivery requires an order of at least {amount}."
        if language == "en"
        else f"Delivery ke liye kam az kam {amount} ka order chahiye."
    )
