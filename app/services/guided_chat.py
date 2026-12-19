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
    serving,
    set_customer_details,
    set_order_details,
)
from app.models import Branch, CustomerOrder, MenuItem
from app.services import cart_edits, menu_cache, orders, waiter
from app.services.cart import CartError, change_cart, view_cart
from app.services.menu_names import clean_selection, parse_addition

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


async def handle(
    ctx: ToolContext, text: str, action: str | None, cart=None
) -> AgentResult | None:
    session = ctx.session
    normalized = text.strip()
    flags = dict(session.suggestions_offered)
    active = flags.get("active")
    word = normalized.lower().strip(".!")
    en = session.language == "en"
    if (
        handled := await waiter.reply(ctx, text, action, cart, change_cart)
    ) is not None:
        return handled
    if (
        not action
        and (handled := await waiter.drink_selections(ctx, text, cart, change_cart))
        is not None
    ):
        return handled
    if (
        not action
        and re.search(r"\b(kon|kaun|who)\b.*\b(khata|khaye|eats|would)\b", word)
        and "naan" in word
    ):
        reply = "Okay, no naan 👍" if en else "Theek hai, naan nahi 👍"
        if active == "side_bundle" and (cart or {}).get("lines"):
            main = next((l for l in cart["lines"] if l.get("course") == "main"), None)
            if main:
                bundle = waiter.bundle_prompt(
                    ctx, main, [{"code": "SIDE-RAITA"}, {"code": "SIDE-SALAD"}]
                )
                bundle.reply = reply + " " + bundle.reply
                return bundle
        session.suggestions_offered = {**flags, "active": None, "pairing": False}
        if active == "pairing" and flags.get("code") == "MENU045":
            reply += (
                " Would you like raita or salad with biryani?"
                if en
                else " Biryani ke saath raita ya salad lena pasand karenge?"
            )
            return AgentResult(
                reply,
                quick_replies=[
                    chip("Raita", "add_item:SIDE-RAITA"),
                    chip("Salad", "add_item:SIDE-SALAD"),
                ],
            )
        return AgentResult(reply)
    if (
        not action
        and active
        and word in {"haan", "han", "yes", "yes please", "ji haan", "ji", "ok"}
    ):
        action = "accept_" + active
    if (
        not action
        and active
        and re.search(
            r"\b(kon khata|kaun khata|no thanks|nahi chahiye|nahin chahiye|no way|who eats)\b",
            word,
        )
    ):
        action = "decline_suggestion:" + active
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
    addition = parse_addition(text) if not action else None
    if not action and flags.get("edit_request") and menu_cache.snapshot:
        options = {
            i.menu_code: i.name
            for i in menu_cache.snapshot.items
            if i.menu_code in flags.get("edit_options", [])
        }
        found = cart_edits.matches(word, options, menu_cache.snapshot.aliases)
        if len(found) == 1:
            action = "edit_item:" + found[0]
    if not action and active and menu_cache.snapshot:
        offered = [
            i
            for i in menu_cache.snapshot.for_branch(session.branch_id)
            if i.name.casefold() == word and i.course in {"side", "starter", "drink"}
        ]
        if len(offered) == 1:
            action = "add_item:" + offered[0].menu_code
    request = None
    if action and action.startswith("edit_item:") and flags.get("edit_request"):
        code = action.split(":")[1]
        if code in flags["edit_options"]:
            request = list(flags["edit_request"])
            request[3 if flags.get("replacing") else 1] = code
    elif (
        action
        and action.startswith("edit_qty:")
        and re.fullmatch(r"edit_qty:[\w-]+:\d+", action)
    ):
        _, code, qty = action.split(":")
        request = ("set", code, int(qty), "")
    elif not action and cart and not addition:
        request = cart_edits.parse(text)
    if request:
        return await cart_edits.edit(ctx, request, cart, change_cart)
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
            "quantity_request": None,
        }
        cart = (
            cart if cart is not None else await view_cart(ctx.db, session, ctx.settings)
        )
        if missing := missing_details(session):
            return missing
        if not cart["lines"]:
            return AgentResult("Kya order karenge?", quick_replies=CHIPS)
        if not session.customer_id:
            session.suggestions_offered = {
                **session.suggestions_offered,
                "contact_asked": True,
            }
            question = "Order ke liye apna naam aur number bata dein."
            if session.draft_name:
                question = "Phone number bata dein."
            elif session.draft_phone:
                question = "Naam bata dein."
            return AgentResult(question)
        if session.order_type == "delivery" and not (
            session.delivery_address and session.landmark
        ):
            session.suggestions_offered = {
                **session.suggestions_offered,
                "address": True,
            }
            return AgentResult(
                "Delivery address aur koi landmark? Comma se alag likhein."
            )
        if session.order_type == "dine_in" and not session.party_size:
            return AgentResult("Aap kitne log hain?", quick_replies=PARTY)
        return AgentResult(
            "",
            review=await orders.review_order(ctx.db, session, ctx.settings),
            quick_replies=REVIEW,
        )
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
        mains = [l for l in (cart or {}).get("lines", []) if l.get("course") == "main"]
        if action.endswith("separate"):
            return AgentResult(
                "What would the others like?"
                if en
                else "Baqi log kya lena pasand karenge?",
                quick_replies=CHIPS + [DONE],
                suggested_items=[{"code": "MENU079"}]
                if any("biryani" in l["name"].lower() for l in mains)
                else [],
            )
        if mains and session.party_size:
            line = mains[0]
            n = serving(
                line.get("serves_persons") or 1, line["quantity"], session.party_size
            )["suggested_quantity"]
            if line["quantity"] < n <= 20:
                session.suggestions_offered = {
                    **session.suggestions_offered,
                    "active": "serving",
                    "code": line["menu_code"],
                    "qty": n,
                    "version": session.cart_version,
                }
                return AgentResult(
                    f"For {session.party_size} guests, change {line['name']} to {n} plates?"
                    if en
                    else f"{session.party_size} logon ke liye {line['name']} ki {n} plates behtar hongi, {n} kar doon?",
                    quick_replies=[
                        chip("Yes" if en else "Haan", "accept_serving"),
                        chip("No" if en else "Nahi", "decline_suggestion:serving"),
                    ],
                )
        return AgentResult("")
    if active and action in ("accept_" + active, "decline_suggestion:" + active):
        accept = action.startswith("accept")
        session.suggestions_offered = {**flags, active: accept, "active": None}
        if not accept:
            return AgentResult("")
        if active == "serving":
            if flags["version"] != session.cart_version:
                return AgentResult(
                    "Your cart changed." if en else "Cart badal gaya hai."
                )
            return await cart_edits.edit(
                ctx,
                ("set", flags["code"], flags["qty"], ""),
                cart,
                change_cart,
                serving_accepted=True,
            )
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
    selection = (
        action.split(":", 1)[1]
        if action and action.startswith("add_item:")
        else (addition[0] if addition else None)
    )
    if selection:
        quantity = 1 if action and action.startswith("add_item:") else addition[1]
        explicit = not action and clean_selection(text)[1] is not None
        if (
            prompt := await waiter.before_add(ctx, selection, quantity, cart, explicit)
        ) is not None:
            return prompt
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
            name, explicit_quantity = clean_selection(entry["item"])
            quantity = (
                explicit_quantity
                if explicit_quantity is not None
                else entry["quantity"]
            )
            try:
                result = await change_cart(
                    ctx.db,
                    session,
                    name,
                    quantity,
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
    if advance and result.quick_replies:
        return
    if result.quick_replies in (BRANCH_CHIPS, ORDER_CHIPS, PARTY, CHIPS + [DONE]):
        return
    if flags.get("done") and result.reply in {
        "Order ke liye apna naam aur number bata dein.",
        "Phone number bata dein.",
        "Naam bata dein.",
        "Delivery address aur koi landmark? Comma se alag likhein.",
    }:
        return
    if (session.pending_items or lines) and (missing := missing_details(session)):
        ask(missing.reply, missing.quick_replies)
        return
    edited = flags.pop("edited", False)
    if edited:
        session.suggestions_offered = flags
    if not lines:
        if edited:
            session.suggestions_offered = {}
        result.quick_replies = result.quick_replies or CHIPS
        result.reply = result.reply or "Kya order karenge?"
        return
    if session.stage == "review" and session.review_version == session.cart_version:
        result.quick_replies = REVIEW
        return
    if session.stage == "review" and session.customer_id:
        result.review = await orders.review_order(ctx.db, session, ctx.settings)
        result.quick_replies = REVIEW
        return
    if edited:
        result.quick_replies = CHECKOUT
        return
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
    if not advance and (not flags.get("active") or flags.get("active") == "serving"):
        result.quick_replies = result.quick_replies or CHECKOUT
        return
    codes = {line.get("menu_code") for line in lines}
    for kind in ("pairing", "starter", "drink"):
        if (
            kind in flags
            or (kind == "starter" and not dine)
            or (flags.get("active") and flags["active"] != kind)
        ):
            continue
        if kind == "pairing":
            if not mains:
                continue
            choices = await get_pairings(ctx, mains[0]["menu_code"])
            rice = re.search("biryani|rice|pulao", mains[0]["name"], re.IGNORECASE)
            choices = [
                i
                for i in choices
                if i["course"] != "dessert" and not (rice and i["course"] == "bread")
            ]
            choices.sort(key=lambda i: i["course"] == "drink")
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
        if kind == "starter" and any(l.get("course") == "starter" for l in lines):
            continue
        if not choices or (
            kind == "drink" and any(l.get("course") == "drink" for l in lines)
        ):
            continue
        item = choices[0]
        session.suggestions_offered = {**flags, "active": kind, "code": item["code"]}
        chips = [chip("✅ Haan, add karo", "accept_" + kind)]
        if kind == "pairing":
            if (
                mains
                and (bundle := waiter.bundle_prompt(ctx, mains[0], choices)) is not None
            ):
                result.reply = (result.reply + " " + bundle.reply).strip()
                result.quick_replies = bundle.quick_replies
                result.suggested_items = bundle.suggested_items
                return
            question = f"Hamare customers {mains[0]['name']} ke saath {item['name']} bohat enjoy karte hain. Add kar doon?"
            if len(choices) > 1 and {i["name"].lower() for i in choices[:2]} == {
                "raita",
                "salad",
            }:
                question = (
                    "Would you like raita or salad?"
                    if session.language == "en"
                    else "Saath raita ya salad lena pasand karenge?"
                )
                chips = [chip(i["name"], "add_item:" + i["code"]) for i in choices[:2]]
        elif kind == "starter":
            question = f"Khane se pehle kuch try karenge? Hamare {item['name']} famous hain, {item['prep_time_minutes']} minute mein table par."
            if item["code"] == "MENU007" and any(
                i["code"] == "MENU008" for i in choices
            ):
                question = "Khane se pehle kuch try karenge? Hamare Chicken Tikka aur Malai Boti famous hain, 25 minute mein table par."
                chips = [
                    chip("Chicken Tikka", "accept_starter"),
                    chip("Malai Boti", "add_item:MENU008"),
                ]
        else:
            question = (
                f"Aap {session.party_size} log hain, har koi kya piyega?"
                if (session.party_size or 1) >= 2
                else "Pani ya koi drink?"
            )
            chips = [
                chip("💧 " + item["name"], "add_item:" + item["code"]),
                chip("🥤 Drinks dikhao", "browse_drinks"),
            ]
        chips.append(chip("🙌 Nahi, shukriya", "decline_suggestion:" + kind))
        if advance:
            result.suggested_items = (
                choices[:4]
                if kind == "drink"
                else choices[:2]
                if len(chips) == 3
                else [item]
            )
        ask(question, chips)
        return
    if (
        dine
        and (session.party_size or 1) >= 2
        and not flags.get("done")
        and "dessert" not in flags
        and not any(l.get("course") == "dessert" for l in lines)
    ):
        session.suggestions_offered = {**flags, "active": "dessert", "dessert": True}
        ask(
            f"Aap {session.party_size} log hain, har koi kya meetha lega?",
            [
                chip("Meetha dikhao", "browse_desserts"),
                chip("Nahi, shukriya", "decline_suggestion:dessert"),
            ],
        )
        return
    if not session.customer_id:
        if flags.get("contact_asked") and result.reply.endswith("👍"):
            result.quick_replies = [CHECKOUT[1]]
            return
        session.suggestions_offered = {**flags, "contact_asked": True}
        question = "Order ke liye apna naam aur number bata dein."
        if session.draft_name:
            question = "Phone number bata dein."
        elif session.draft_phone:
            question = "Naam bata dein."
        checkout = CHECKOUT
        if (
            mains
            and not flags.get("done")
            and not any(l.get("course") == "dessert" for l in lines)
        ):
            checkout = [
                *CHECKOUT,
                chip(
                    "Desserts" if session.language == "en" else "Meetha dikhao",
                    "browse_desserts",
                ),
            ]
        ask(question, checkout)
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
        "Kya order karenge?": "What would you like to order?",
        "Aap kya order karna chahenge?": "What would you like to order?",
        "Yeh options dekhein 👇": "Here are some options:",
        "Theek hai 👍": "Okay 👍",
        "Zaroor! Pehle bata dein, dine-in, takeaway ya delivery?": "Of course! Dine-in, takeaway or delivery?",
        "Kaunsi branch?": "Which branch?",
        "Aap kitne log hain?": "How many guests?",
        "Aap sab ek hi dish share karenge ya har koi kuch alag lega?": "Will you share or order separately?",
        "Pani ya koi drink?": "Water or another drink?",
        "Order ke liye apna naam aur number bata dein.": "What name and phone number should I use?",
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
    reply = re.sub(
        r"Hamari (.+?) mein branch nahi hai. Hamari branches PECHS aur Gulshan-e-Iqbal hain.",
        r"We have no branch in \1. Please choose PECHS or Gulshan-e-Iqbal.",
        reply,
    )
    return re.sub(
        r"Khane se pehle kuch try karenge\? Hamare (.*?) famous hain, (\d+) minute mein table par.",
        r"Would you like \1 as a starter? It takes \2 minutes.",
        reply,
    )


def money(amount):
    from decimal import Decimal

    value = Decimal(str(amount))
    return f"Rs {value:,.0f}" if value == int(value) else f"Rs {value:,.2f}"


def roman_reply(reply):
    phrases = {
        "No order yet.": "Abhi koi order nahi hai.",
        "Please review your current cart first.": "Pehle apna cart dekh lein.",
        "Please choose a current suggestion.": "Abhi diye gaye options mein se chunein.",
        "Please choose an available branch.": "Kaunsi branch?",
        "Please choose a branch.": "Kaunsi branch?",
        "Please choose a quantity from 1 to 20.": "1 se 20 tak quantity bata dein.",
        "Your cart is empty.": "Aap ka cart khaali hai.",
        "How can I help?": "Kya madad kar sakta hoon?",
        "Please enter a valid phone number, for example 03XX-XXXXXXX.": "Sahi phone number bata dein, jaise 03XX-XXXXXXX.",
        "Please choose a branch first.": "Pehle branch bata dein.",
        "Please choose an order type first.": "Dine-in, takeaway ya delivery?",
        "That item is not in the cart.": "Yeh item cart mein nahi hai.",
        "Please choose:": "Kaunsa item chahiye?",
        "No matching available item found.": "Yeh item available nahi hai.",
        "The maximum is 20 per item; for larger orders ask staff.": "Ek item 20 tak le sakte hain. Zyada ke liye staff se rabta karein.",
        "Please provide a name of up to 120 characters.": "Naam 120 huroof tak likhein.",
        "The cart changed; please review the order again.": "Cart badal gaya hai, order dobara dekh lein.",
        "Please review your branch and contact details again.": "Branch aur apni details dobara dekh lein.",
        "The order details changed; please review again.": "Order badal gaya hai, dobara dekh lein.",
        "Order review is unavailable; please review again.": "Order dobara dekh lein.",
        "Please keep details within 500 characters.": "Details 500 huroof tak likhein.",
    }
    reply = phrases.get(reply, reply)
    reply = re.sub(r"^You selected:? (.+)\.$", r"Aap ne \1 select kiya.", reply)
    return re.sub(
        r"^Delivery needs (.+?) more in food items\.",
        r"Delivery ke liye \1 ka aur khana add karein.",
        reply,
    )


def localize_chips(chips, language):
    english = {
        "✅ Bas itna hi": "✅ Done",
        "➕ Aur kuch add karna hai": "➕ Add more",
        "✏️ Kuch change karna hai": "✏️ Make changes",
        "🍽️ Share karenge": "🍽️ Share",
        "🍴 Alag alag": "🍴 Separate",
        "✅ Haan, add karo": "✅ Yes, add it",
        "🙌 Nahi, shukriya": "🙌 No, thanks",
        "🥤 Drinks dikhao": "🥤 Show drinks",
    }
    roman = {
        "🌶️ Something spicy": "🌶️ Kuch teekha",
        "📋 Full menu": "📋 Poora menu",
        "⭐ Famous dishes": "⭐ Mashhoor dishes",
    }
    labels = english if language == "en" else roman
    return [
        {**c, "label": labels.get(c["label"], c["label"])} if isinstance(c, dict) else c
        for c in chips
    ]
