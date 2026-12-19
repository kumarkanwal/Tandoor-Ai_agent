"""Conservative rules for stateless menu discovery."""

import math
import re
from functools import lru_cache

from sqlalchemy import or_, select

from app.ai.agent import AgentResult
from app.ai.document_builder import _profile_documents
from app.ai.embeddings import embed_query, embed_texts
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


CATEGORIES = {
    "pakistani": "Pakistani",
    "bbq": "BBQ",
    "fast-food": "Fast Food",
    "pizza-italian": "Pizza & Italian",
    "chinese": "Chinese",
    "breakfast": "Breakfast",
    "desserts": "Desserts",
    "drinks": "Drinks",
    "sides": "Sides",
}


def category_key(item):
    if item.course in {"side", "bread"}:
        return "sides"
    if item.course == "drink":
        return "drinks"
    if item.course == "dessert":
        return "desserts"
    category = (item.category or "").casefold()
    if category in {"sides", "bread"}:
        return "sides"
    if category in {"beverages", "drinks"}:
        return "drinks"
    if category == "desserts":
        return "desserts"
    for key, terms in {
        "pakistani": ("pakistani",),
        "bbq": ("bbq",),
        "fast-food": ("fast food",),
        "pizza-italian": ("pizza", "italian"),
        "chinese": ("chinese", "continental"),
        "breakfast": ("breakfast",),
    }.items():
        if any(term in category for term in terms):
            return key
    return None


async def browse_category(db, session, action, language):
    match = re.fullmatch(r"browse_category:([a-z-]+):(\d+)", action)
    if not match or match[1] not in CATEGORIES:
        return None
    key, offset = match[1], int(match[2])
    if offset > 10000:
        return None
    items = (
        menu_cache.snapshot.for_branch(session.branch_id)
        if menu_cache.snapshot is not None
        else list(
            (await db.scalars(available(select(MenuItem), session.branch_id))).all()
        )
    )
    items = sorted(
        (i for i in items if category_key(i) == key), key=lambda i: i.menu_code
    )
    page = items[offset : offset + 8]
    chips = []
    if offset + 8 < len(items):
        chips.append(
            {
                "label": "Aur dikhao" if language != "en" else "Show more",
                "action": f"browse_category:{key}:{offset + 8}",
            }
        )
    chips.append({"label": "Categories", "action": "browse_menu"})
    return AgentResult(
        ("Yeh options dekhein 👇" if language != "en" else "Here are some options:")
        if page
        else (
            "Filhal koi option available nahi hai."
            if language != "en"
            else "No options available right now."
        ),
        suggested_items=[describe(i) for i in page],
        quick_replies=chips,
    )


async def browse(db, session, action: str, language: str) -> AgentResult | None:
    if action == "browse_menu":
        return AgentResult(
            "Categories chunein 👇" if language != "en" else "Choose a category 👇",
            quick_replies=[
                {"label": label, "action": "browse_category:" + key + ":0"}
                for key, label in CATEGORIES.items()
            ],
        )
    if action.startswith("browse_category:"):
        return await browse_category(db, session, action, language)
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
            : (None if action in ("browse_menu", "browse_rice") else 6)
        ]
        reply = (
            (
                "Yeh options dekhein 👇"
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
                    None if action in ("browse_menu", "browse_rice") else 6
                )
            )
        ).all()
    )
    reply = (
        (
            "Yeh options dekhein 👇"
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


EXAMPLES = {
    "browse_featured": "What dishes do people love the most here?",
    "browse_spicy": "Something fiery with lots of chilli heat",
    "browse_veg": "Show meatless plant based food",
    "browse_desserts": "I'd love something sugary after my meal",
    "browse_drinks": "What can I sip with my meal?",
    "browse_rice": "Show me your basmati dishes",
    "browse_bbq": "Show me charcoal grilled meat",
    "browse_menu": "What can I eat here?",
}
_vectors = {}


async def warm_intents():
    global _vectors
    vectors = await embed_texts(list(EXAMPLES.values()), "search_query")
    _vectors = dict(zip(EXAMPLES, vectors, strict=True))


def cosine(a, b):
    norm = math.hypot(*a) * math.hypot(*b)
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0


async def semantic_route(text):
    if not _vectors or len(text) > 90 or not re.fullmatch(r"[a-zA-Z '?!.]+", text):
        return None
    if not re.search(
        r"\b(eat|food|dishes|meal|something|craving|recommend|khaana|khana|suggest|show)\b",
        text,
        re.IGNORECASE,
    ):
        return None
    if re.search(
        r"\b(add|order|cancel|confirm|branch|deliver\w*|table|allerg\w*|without|not|no|and|or|cart|price|cost|phone|address|pechs|gulshan|spicy|rice|veg|menu|famous)\b",
        text,
        re.IGNORECASE,
    ):
        return None
    try:
        query = await embed_query(text)
        ranked = sorted(
            ((cosine(query, v), k) for k, v in _vectors.items()), reverse=True
        )
    except Exception:  # noqa: BLE001 - optional shortcut, preserve free text
        return None
    score, intent = ranked[0]
    return intent if score >= 0.77 and score - ranked[1][0] >= 0.06 else None


@lru_cache(maxsize=1)
def faq_cache():
    return {
        key.strip(): value.strip()
        for section in _profile_documents()
        if "Quick reference" in section.title
        for line in section.content.splitlines()
        if "|" in line
        for key, value in [line.split("|", 1)]
        if key.strip()
        in {"Branches / hours", "Payment options", "Ordering channels", "Fulfillment"}
    }


def faq(text):
    question = text.casefold().strip(" ?!.")
    for pattern, key in (
        (
            r"(?:what are your |opening |business |restaurant )?hours|when (?:are you open|do you close)",
            "Branches / hours",
        ),
        (
            r"(?:what are your )?payment (?:methods|options)|how can i pay",
            "Payment options",
        ),
        (r"how can i order|ordering channels", "Ordering channels"),
        (r"what order types do you offer|fulfillment options", "Fulfillment"),
    ):
        if re.fullmatch(pattern, question) and (answer := faq_cache().get(key)):
            return AgentResult(f"{key} · {answer}", quick_replies=CHIPS)
    return None
