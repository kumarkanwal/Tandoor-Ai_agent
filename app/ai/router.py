"""Conservative rules for stateless menu discovery."""

import re

from sqlalchemy import or_, select

from app.ai.agent import AgentResult
from app.ai.tools.session_tools import available, describe
from app.models import MenuItem
from app.services import menu_cache

CHIPS = [
    {"label": "🌶️ Something spicy", "action": "browse_spicy"},
    {"label": "🍚 Rice", "action": "browse_rice"},
    {"label": "⭐ Famous dishes", "action": "browse_featured"},
    {"label": "📋 Full menu", "action": "browse_menu"},
]


def route_message(text: str) -> str | None:
    text = re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()
    if re.search(
        r"\b(add|order|confirm|cancel|track|status|complaint|feedback|parcel|pickup|dine|takeaway|table|people|persons|log|qty|quantity|do|dena|dedo|kar(den|do)|phone|address|pechs|gulshan)\b",
        text,
    ):
        return None
    matches = []
    for intent, pattern in {
        "browse_spicy": r"\b(spicy|spice|teekha|tikha|mirch|mirchi)\b",
        "browse_rice": r"\b(rice|chawal|biryani|biryaniyan|pulao)\b",
        "browse_featured": r"\b(famous|popular|best|special|featured)\b",
        "browse_menu": r"\bmenu\b",
        "browse_bbq": r"\b(bbq|barbecue)\b",
        "browse_veg": r"\b(vegetarian|veggie|veg)\b",
        "browse_drinks": r"\b(drinks|beverages|drink)\b",
        "browse_desserts": r"\b(dessert|desserts|sweet)\b",
    }.items():
        if re.search(pattern, text):
            matches.append(intent)
    if re.search(r"\b(delivery|deliver|timing|time|khula|location|branch)\b", text):
        return None
    return matches[0] if len(matches) == 1 else None


async def browse(db, session, action: str, language: str) -> AgentResult | None:
    if action not in {chip["action"] for chip in CHIPS} | {
        "browse_bbq",
        "browse_veg",
        "browse_drinks",
        "browse_desserts",
    }:
        return None
    if menu_cache.snapshot is not None:
        items = menu_cache.snapshot.for_branch(session.branch_id)

        def matches(item):
            name = item.name.casefold()
            return {
                "browse_spicy": lambda: (item.spice_level or 0) >= 2,
                "browse_rice": lambda: any(
                    term in name for term in ("rice", "biryani", "pulao")
                ),
                "browse_featured": lambda: item.is_featured,
                "browse_bbq": lambda: any(
                    term in name for term in ("tikka", "boti", "seekh", "bbq")
                ),
                "browse_veg": lambda: item.is_vegetarian,
                "browse_drinks": lambda: item.course == "drink",
                "browse_desserts": lambda: item.course == "dessert",
                "browse_menu": lambda: True,
            }[action]()

        items = sorted(filter(matches, items), key=lambda item: item.menu_code)[
            : (118 if action == "browse_menu" else 6)
        ]
        reply = (
            (
                "Yeh options dekhein:"
                if language == "roman_ur"
                else "Here are some options:"
            )
            if items
            else (
                "Filhal koi option available nahi hai."
                if language == "roman_ur"
                else "There are no available options right now."
            )
        )
        return AgentResult(
            reply=reply,
            suggested_items=[describe(item) for item in items],
            quick_replies=[chip for chip in CHIPS if chip["action"] != action],
        )
    stmt = available(select(MenuItem), session.branch_id)
    filters = {
        "browse_spicy": MenuItem.spice_level >= 2,
        "browse_rice": or_(
            *(MenuItem.name.ilike(f"%{term}%") for term in ("rice", "biryani", "pulao"))
        ),
        "browse_featured": MenuItem.is_featured.is_(True),
        "browse_bbq": or_(
            *(
                MenuItem.name.ilike(f"%{term}%")
                for term in ("tikka", "boti", "seekh", "bbq")
            )
        ),
        "browse_veg": MenuItem.is_vegetarian.is_(True),
        "browse_drinks": MenuItem.course == "drink",
        "browse_desserts": MenuItem.course == "dessert",
    }
    if action in filters:
        stmt = stmt.where(filters[action])
    items = list(
        (
            await db.scalars(
                stmt.order_by(MenuItem.menu_code).limit(
                    118 if action == "browse_menu" else 6
                )
            )
        ).all()
    )
    reply = (
        ("Yeh options dekhein:" if language == "roman_ur" else "Here are some options:")
        if items
        else (
            "Filhal koi option available nahi hai."
            if language == "roman_ur"
            else "There are no available options right now."
        )
    )
    return AgentResult(
        reply=reply,
        suggested_items=[describe(item) for item in items],
        quick_replies=[chip for chip in CHIPS if chip["action"] != action],
    )
