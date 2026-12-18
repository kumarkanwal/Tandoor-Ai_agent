"""Deterministic steps for collecting order details without losing selections."""

import re

from sqlalchemy import select

from app.ai.agent import AgentResult
from app.ai.router import CHIPS
from app.ai.tools.session_tools import (
    ToolContext,
    available,
    describe,
    get_pairings,
    normalize_branch_code,
    normalize_order_type,
    set_customer_details,
    set_order_details,
)
from app.models import Branch, CustomerOrder, MenuItem
from app.services import menu_cache, orders
from app.services.cart import CartError, change_cart

ORDER_CHIPS = [
    {"label": "🍽️ Dine-in", "action": "set_order_type:dine_in"},
    {"label": "🛍️ Takeaway", "action": "set_order_type:takeaway"},
    {"label": "🛵 Delivery", "action": "set_order_type:delivery"},
]
BRANCH_CHIPS = [
    {"label": "PECHS", "action": "set_branch:UTG-KHI-001"},
    {"label": "Gulshan-e-Iqbal", "action": "set_branch:UTG-KHI-002"},
]


def missing_details(session) -> AgentResult | None:
    if not session.order_type:
        return AgentResult(
            reply="Zaroor! Pehle bata dein, dine-in, takeaway ya delivery?",
            quick_replies=ORDER_CHIPS,
        )
    if not session.branch_id:
        return AgentResult(reply="Kaunsi branch?", quick_replies=BRANCH_CHIPS)
    return None


async def handle(ctx: ToolContext, text: str, action: str | None) -> AgentResult | None:
    session = ctx.session
    normalized = text.strip()
    flags = dict(session.suggestions_offered)
    active = flags.get("active")
    word = normalized.lower().strip(".!")
    if not action:
        if session.stage == "review" and word in {
            "yes",
            "confirm",
            "confirm order",
            "haan",
            "han",
            "yes please",
        }:
            action = "confirm_order"
        elif session.stage == "review" and word in {"no", "nahi", "change"}:
            action = "cancel_review"
        elif word in {"bas itna hi", "done", "that's all"}:
            action = "done_adding"
        elif active and word in {"no", "nahi", "nahin", "no thanks"}:
            action = "decline_suggestion:" + active
        elif active in ("pairing", "starter") and word in {"yes", "haan", "han"}:
            action = "accept_" + active
        elif word in {"share", "share karenge", "alag alag", "separate"}:
            action = "share_mode:" + (
                "share" if word.startswith("share") else "separate"
            )
        elif session.order_type == "dine_in" and (
            party := re.fullmatch(r"(?:hum )?(\d{1,3})(?: log)?(?: hain)?", word)
        ):
            action = "set_party_size:" + party[1]
    if (
        action
        and action.startswith("set_branch:")
        and not normalize_branch_code(action.split(":", 1)[1])
    ):
        normalized = action.split(":", 1)[1] + " branch"
        action = None
    if action == "new_order":
        if session.stage == "ordered":
            for key in (
                "order_type",
                "branch_id",
                "party_size",
                "customer_id",
                "draft_name",
                "draft_phone",
                "delivery_address",
                "landmark",
                "scheduled_for",
                "special_instructions",
                "review_version",
                "review_fingerprint",
            ):
                setattr(session, key, None)
            session.stage = "browsing"
            session.suggestions_offered = {}
            session.pending_items = []
            session.cart_version += 1
        return AgentResult("Aap kya order karna chahenge?", quick_replies=CHIPS)
    if action == "track_order":
        query = select(CustomerOrder).where(CustomerOrder.session_id == session.id)
        if word.startswith("track order "):
            query = query.where(CustomerOrder.order_number == word.split()[-1].upper())
        order = await ctx.db.scalar(query.order_by(CustomerOrder.id.desc()).limit(1))
        return AgentResult(
            f"{order.order_number} · {order.status}" if order else "No order yet."
        )
    if action == "confirm_order":
        if session.stage != "review" or session.review_version != session.cart_version:
            return AgentResult("Please review your current cart first.")
        placed = await orders.place_order(
            ctx.db,
            session,
            ctx.settings,
            orders.confirmation_token(session, ctx.settings),
            True,
        )
        return (
            AgentResult("", review=placed)
            if placed.get("review_required")
            else AgentResult("", order=placed)
        )
    if action == "cancel_review":
        session.stage = "cart"
        session.review_version = None
        session.review_fingerprint = None
        return AgentResult("Kya change karna hai?", quick_replies=CHIPS + [DONE])
    if action == "done_adding":
        session.suggestions_offered = {
            **flags,
            "active": None,
            "pairing": False,
            "starter": False,
            "drink": False,
            "done": True,
        }
        return AgentResult("")
    if action and action.startswith("set_party_size:"):
        n = action.split(":")[1]
        if not n.isdecimal() or not 1 <= int(n) <= 100:
            return AgentResult(
                "Kitne log? 1–100 mein number likhein.", quick_replies=PARTY
            )
        await set_order_details(ctx, party_size=int(n))
        return AgentResult("")
    if action in ("share_mode:share", "share_mode:separate"):
        session.suggestions_offered = {**flags, "share": action.endswith(":share")}
        return AgentResult("")
    if active and action in ("accept_" + active, "decline_suggestion:" + active):
        accept = action.startswith("accept")
        session.suggestions_offered = {**flags, active: accept, "active": None}
        if not accept:
            return AgentResult("")
        action = "add_item:" + flags["code"]
    if action and action.startswith(("accept_", "decline_suggestion:")):
        return AgentResult("Please choose a current suggestion.")
    if (
        not action
        and flags.get("address")
        and "," not in normalized
        and (session.delivery_address or session.landmark)
    ):
        if session.delivery_address:
            await set_customer_details(ctx, landmark=normalized)
        else:
            await set_customer_details(ctx, delivery_address=normalized)
        session.suggestions_offered = {**flags, "address": False}
        return AgentResult("")
    if not action and flags.get("address") and "," in normalized:
        address, landmark = normalized.rsplit(",", 1)
        await set_customer_details(
            ctx, delivery_address=address.strip(), landmark=landmark.strip()
        )
        session.suggestions_offered = {**flags, "address": False}
        return AgentResult("")
    if (
        not action
        and session.draft_name
        and not session.draft_phone
        and re.fullmatch(r"(?:\+92|0)3[\d -]{9,13}", normalized)
    ):
        await set_customer_details(ctx, phone=normalized)
        return AgentResult("")
    if not action and (
        details := re.fullmatch(
            r"([^\d,]+?)[,\s]+((?:\+?92|0)3[\d -]{9,13})", normalized
        )
    ):
        await set_customer_details(ctx, name=details[1], phone=details[2])
        return AgentResult("")
    if word in {"order", "place order", "i want to order", "order karna hai"}:
        return missing_details(session) or AgentResult("Kya order karenge?")
    normalized = re.sub(
        r"^select\s+(?=.+ branch$)", "", normalized, flags=re.IGNORECASE
    )
    add = re.fullmatch(r"add\s+(\d+)\s+(.+)", normalized, re.IGNORECASE)
    selection = (
        action.split(":", 1)[1]
        if action and action.startswith("add_item:")
        else (add.group(2).strip() if add else None)
    )
    if selection:
        quantity = 1 if action and action.startswith("add_item:") else int(add.group(1))
        if not 1 <= quantity <= 20:
            return AgentResult(reply="Please choose a quantity from 1 to 20.")
        if active:
            session.suggestions_offered = {
                **session.suggestions_offered,
                "active": None,
                active: True,
            }
        pending = list(session.pending_items or [])
        pending.append({"item": selection, "quantity": quantity})
        session.pending_items = pending
    elif action and action.startswith("set_order_type:"):
        try:
            value = normalize_order_type(action.split(":", 1)[1])
        except CartError:
            return missing_details(session)
        await set_order_details(ctx, order_type=value)
    elif action and action.startswith("set_branch:"):
        branch = action.split(":", 1)[1]
        if not normalize_branch_code(branch):
            return AgentResult(
                reply="Please choose an available branch.", quick_replies=BRANCH_CHIPS
            )
        await set_order_details(ctx, branch=branch)
    elif re.fullmatch(
        r"(?:select\s+)?(.+?)\s+branch", normalized, re.IGNORECASE
    ) and not normalize_branch_code(
        re.sub(r"^select\s+", "", normalized, flags=re.IGNORECASE)
    ):
        match = re.fullmatch(r"(?:select\s+)?(.+?)\s+branch", normalized, re.IGNORECASE)
        place = re.sub(r"[^\w -]", "", match.group(1))[:50]
        return AgentResult(
            reply=f"Hamari {place} mein branch nahi hai. Hamari branches PECHS aur Gulshan-e-Iqbal hain.",
            quick_replies=BRANCH_CHIPS,
        )
    elif normalize_branch_code(normalized):
        await set_order_details(ctx, branch=normalized)
    else:
        try:
            value = normalize_order_type(normalized)
        except CartError:
            return None
        await set_order_details(ctx, order_type=value)

    if missing := missing_details(session):
        return missing
    return await apply_pending(ctx)


async def apply_pending(ctx):
    session = ctx.session
    if session.pending_items:
        added, remaining = [], []
        for entry in session.pending_items:
            try:
                result = await change_cart(
                    ctx.db,
                    session,
                    entry["item"],
                    entry["quantity"],
                    entry.get("note"),
                    "add",
                )
                added.append(result["item"])
            except CartError:
                remaining.append(entry)
        session.pending_items = []
        message = (
            f"✅ {', '.join(added)} add ho gaya!"
            if added
            else "Yeh item is branch mein available nahi hai."
        )
        if remaining and added:
            message += " Kuch items available nahi hain."
        return AgentResult(reply=message)
    return AgentResult(reply="Shukriya! Aap kya order karna chahenge?")


async def state_answer(db, session, text: str, cart: dict) -> AgentResult | None:
    if re.search(r"\bwhich branch\b.*\b(select|chosen|choose)\b", text, re.IGNORECASE):
        branch = await db.get(Branch, session.branch_id) if session.branch_id else None
        return AgentResult(
            reply=f"You selected {branch.name}."
            if branch
            else "Please choose a branch.",
            quick_replies=[] if branch else BRANCH_CHIPS,
        )
    if re.search(r"\bwhat\b.*\b(add|added|selected)\b", text, re.IGNORECASE):
        by_code = (
            {i.menu_code: i.name for i in menu_cache.snapshot.items}
            if menu_cache.snapshot
            else {}
        )
        names = [line["name"] for line in cart["lines"]] + [
            by_code.get(entry["item"], entry["item"])
            for entry in (session.pending_items or [])
        ]
        return AgentResult(
            reply=f"You selected: {', '.join(names)}."
            if names
            else "Your cart is empty."
        )
    return None


def chip(label, action):
    return {"label": label, "action": action}


PARTY = [chip(n, "set_party_size:" + n) for n in ("1", "2", "3", "4", "5+")]
DONE = chip("✅ Bas itna hi", "done_adding")
CHECKOUT = [DONE, chip("➕ Aur kuch add karna hai", "browse_featured")]
REVIEW = [
    chip("✅ Confirm order", "confirm_order"),
    chip("✏️ Kuch change karna hai", "cancel_review"),
]
PLACED = [chip("📦 Track order", "track_order"), chip("🍽️ New order", "new_order")]


async def guide(ctx, result, cart, advance):
    session = ctx.session
    result.quick_replies = getattr(result, "quick_replies", [])
    lines = cart["lines"]
    flags = dict(session.suggestions_offered)

    def ask(question, chips):
        if advance or not result.reply:
            result.reply = (result.reply + " " + question).strip()
        result.quick_replies = chips

    if result.order or session.stage == "ordered":
        result.quick_replies = PLACED
        return
    if result.review and "confirmation_token" in result.review:
        result.quick_replies = REVIEW
        return
    if result.quick_replies in (BRANCH_CHIPS, ORDER_CHIPS, PARTY, CHIPS + [DONE]):
        return
    if (session.pending_items or lines) and (missing := missing_details(session)):
        ask(missing.reply, missing.quick_replies)
        return
    if not lines:
        result.quick_replies = result.quick_replies or CHIPS
        result.reply = result.reply or "Kya order karenge?"
        return
    if session.stage == "review" and session.review_version == session.cart_version:
        result.quick_replies = REVIEW
        return
    if result.reply.startswith("✅"):
        count = sum(line["quantity"] for line in lines)
        result.reply += f" Cart: {count} item{'s' if count != 1 else ''} · Rs {cart['bill']['total']}"
    dine = session.order_type == "dine_in"
    if dine and not session.party_size:
        ask("Aap kitne log hain?", PARTY)
        return
    mains = [line for line in lines if line.get("course") in ("main", "starter")]
    if (
        mains
        and (session.party_size or 1) >= 2
        and "share" not in flags
        and not flags.get("done")
    ):
        ask(
            "Aap sab ek hi dish share karenge ya har koi kuch alag lega?",
            [
                chip("🍽️ Share karenge", "share_mode:share"),
                chip("🍴 Alag alag", "share_mode:separate"),
            ],
        )
        return
    if not advance and not flags.get("active"):
        result.quick_replies = result.quick_replies or CHECKOUT
        return
    codes = {line.get("menu_code") for line in lines}
    for kind in ("pairing", "starter", "drink"):
        if kind in flags or (kind == "starter" and not dine):
            continue
        if kind == "pairing":
            if not mains:
                continue
            choices = await get_pairings(ctx, mains[0]["menu_code"])
            choices.sort(key=lambda i: i["course"] not in ("side", "bread"))
        else:
            items = (
                menu_cache.snapshot.for_branch(session.branch_id)
                if menu_cache.snapshot
                else (
                    await ctx.db.scalars(
                        available(
                            select(MenuItem).where(MenuItem.course == kind),
                            session.branch_id,
                        ).order_by(MenuItem.menu_code)
                    )
                ).all()
            )
            choices = [describe(i) for i in items if i.course == kind]
            choices.sort(
                key=lambda i: (
                    not i["name"].lower().startswith("mineral water"),
                    i["code"],
                )
            )
        choices = [
            i for i in choices if i["code"] not in codes and i["price_pkr"] is not None
        ]
        if not choices or (
            kind == "drink" and any(l.get("course") == "drink" for l in lines)
        ):
            continue
        item = choices[0]
        session.suggestions_offered = {**flags, "active": kind, "code": item["code"]}
        chips = [chip("✅ Haan, add karo", "accept_" + kind)]
        if kind == "pairing":
            question = f"Hamare customers {mains[0]['name']} ke saath {item['name']} bohat enjoy karte hain. Add kar doon?"
        elif kind == "starter":
            question = f"Khane se pehle kuch try karenge? Hamare {item['name']} famous hain, {item['prep_time_minutes']} minute mein table par."
        else:
            question = "Pani ya koi drink?"
            chips = [
                chip("💧 " + item["name"], "add_item:" + item["code"]),
                chip("🥤 Drinks dikhao", "browse_drinks"),
            ]
        chips.append(chip("🙌 Nahi, shukriya", "decline_suggestion:" + kind))
        if advance:
            result.suggested_items = choices[:4] if kind == "drink" else [item]
        ask(question, chips)
        return
    if not session.customer_id:
        question = "Order ke liye naam aur number bata dein."
        if session.draft_name:
            question = "Phone number bata dein."
        elif session.draft_phone:
            question = "Naam bata dein."
        ask(question, CHECKOUT)
    elif session.order_type == "delivery" and not (
        session.delivery_address and session.landmark
    ):
        session.suggestions_offered = {**flags, "address": True}
        question = "Delivery address aur koi landmark? Comma se alag likhein."
        if session.delivery_address:
            question = "Koi landmark bata dein."
        elif session.landmark:
            question = "Delivery address bata dein."
        ask(question, [])
    else:
        result.review = await orders.review_order(ctx.db, session, ctx.settings)
        result.quick_replies = REVIEW


def english_reply(reply):
    # Keep dish names, branch names and server-calculated totals intact.
    phrases = {
        "Zaroor! Pehle bata dein, dine-in, takeaway ya delivery?": "Of course! Dine-in, takeaway or delivery?",
        "Kaunsi branch?": "Which branch?",
        "Aap kitne log hain?": "How many guests?",
        "Aap sab ek hi dish share karenge ya har koi kuch alag lega?": "Will you share or order separately?",
        "Pani ya koi drink?": "Water or another drink?",
        "Order ke liye naam aur number bata dein.": "What name and phone number should I use?",
        "Naam bata dein.": "What name should I use?",
        "Phone number bata dein.": "What phone number should I use?",
        "Delivery address aur koi landmark? Comma se alag likhein.": "What is the delivery address and a nearby landmark? Separate them with a comma.",
        "Koi landmark bata dein.": "What is a nearby landmark?",
        "Delivery address bata dein.": "What is your delivery address?",
        "Shukriya! Aap kya order karna chahenge?": "Thanks! What would you like to order?",
        "Kya change karna hai?": "What would you like to change?",
        "Kitne log? 1–100 mein number likhein.": "How many guests? Enter a number from 1 to 100.",
        " add ho gaya!": " added!",
        "Yeh item is branch mein available nahi hai.": "That item is unavailable at this branch.",
        "Kuch items available nahi hain.": "Some items are unavailable.",
    }
    for original, translated in phrases.items():
        reply = reply.replace(original, translated)
    reply = re.sub(
        r"Hamare customers (.*?) ke saath (.*?) bohat enjoy karte hain. Add kar doon\?",
        r"Guests enjoy \2 with \1. Would you like to add it?",
        reply,
    )
    return re.sub(
        r"Khane se pehle kuch try karenge\? Hamare (.*?) famous hain, (\d+) minute mein table par.",
        r"Would you like \1 as a starter? It takes \2 minutes.",
        reply,
    )
