"""Explicit, party-aware quantity choices for shared dishes and individual drinks."""

import re

from sqlalchemy import select

from app.ai.agent import AgentResult
from app.ai.tools.session_tools import available
from app.models import MenuItem
from app.services import cart_edits, menu_cache
from app.services.menu_names import quantity_word


def chip(label, action):
    return {"label": label, "action": action}


def suggested_quantity(guests):
    return min(20, max(1, (guests + 1) // 2))


async def menu_items(ctx):
    if menu_cache.snapshot is not None:
        return menu_cache.snapshot.for_branch(ctx.session.branch_id)
    return list(
        (await ctx.db.scalars(available(select(MenuItem), ctx.session.branch_id))).all()
    )


def quantity_prompt(ctx, code, name, course):
    session = ctx.session
    guests = session.party_size or 1
    shared = course in {"side", "bread"}
    suggested = suggested_quantity(guests) if shared else guests
    session.suggestions_offered = {
        **session.suggestions_offered,
        "quantity_request": {"code": code, "name": name, "course": course},
        "active": None,
    }
    if shared:
        question = f"Aap {guests} log hain, {name} kitne?"
    elif course == "drink":
        question = f"Aap {guests} log hain, har koi kya piyega?"
    else:
        question = f"Aap {guests} log hain, har koi kya meetha lega?"
    amounts = list(dict.fromkeys([suggested, min(20, guests), min(20, suggested * 2)]))
    return AgentResult(
        question,
        quick_replies=[
            *(chip(str(n), f"waiter_qty:{code}:{n}") for n in amounts),
            chip("Khud batata hoon", "waiter_custom"),
        ],
    )


def bundle_prompt(ctx, main, choices):
    by_code = {item["code"]: item for item in choices}
    if not {"SIDE-RAITA", "SIDE-SALAD"} <= by_code.keys():
        return None
    guests = ctx.session.party_size or 1
    n = suggested_quantity(guests)
    label = next(
        (
            word.title()
            for word in ("biryani", "pulao", "karahi", "bbq")
            if word in main["name"].casefold()
        ),
        main["name"],
    )
    ctx.session.suggestions_offered = {
        **ctx.session.suggestions_offered,
        "active": "side_bundle",
        "pairing": True,
        "bundle_quantity": n,
    }
    return AgentResult(
        f"{label} ke saath raita aur salad dono le aaun? Aap {guests} log hain.",
        quick_replies=[
            chip(f"✅ Dono ({n} raita + {n} salad)", "waiter_bundle:both"),
            chip("Sirf raita", "waiter_bundle:raita"),
            chip("Sirf salad", "waiter_bundle:salad"),
            chip("Nahi, shukriya", "waiter_bundle:no"),
        ],
        suggested_items=[{"code": "SIDE-RAITA"}, {"code": "SIDE-SALAD"}],
    )


async def before_add(ctx, selection, quantity, cart, explicit_quantity=False):
    session = ctx.session
    guests = session.party_size or 1
    if (
        guests < 2
        or not session.order_type
        or not session.branch_id
        or explicit_quantity
    ):
        return None
    items = await menu_items(ctx)
    aliases = menu_cache.snapshot.aliases if menu_cache.snapshot else ()
    names = {i.menu_code: i.name for i in items}
    codes = (
        [selection]
        if selection in names
        else cart_edits.matches(selection.casefold(), names, aliases)
    )
    if len(codes) != 1:
        return None
    item = next(i for i in items if i.menu_code == codes[0])
    lines = (cart or {}).get("lines", [])
    shared = (
        item.course in {"side", "bread"}
        and session.suggestions_offered.get("share") is not False
        and any(line.get("course") == "main" for line in lines)
    )
    if shared or item.course in {"drink", "dessert"}:
        return quantity_prompt(ctx, item.menu_code, item.name, item.course)
    return None


async def reply(ctx, text, action, cart, change):
    session = ctx.session
    flags = dict(session.suggestions_offered)
    word = " ".join(text.casefold().strip(" .!?,").split())
    active = flags.get("active")
    request = flags.get("quantity_request")
    if active == "side_bundle" and not action:
        if word in {"dono", "haan dono", "both", "yes both", "haan", "yes"}:
            action = "waiter_bundle:both"
        elif word in {"sirf raita", "only raita", "raita"}:
            action = "waiter_bundle:raita"
        elif word in {"sirf salad", "only salad", "salad"}:
            action = "waiter_bundle:salad"
        elif word in {"nahi", "nahin", "no", "nahi shukriya", "no thanks"}:
            action = "waiter_bundle:no"
    if action and action.startswith("waiter_bundle:") and active == "side_bundle":
        choice = action.split(":", 1)[1]
        session.suggestions_offered = {**flags, "active": None}
        if choice == "no":
            return AgentResult("Theek hai 👍")
        if choice in {"raita", "salad"}:
            return quantity_prompt(
                ctx, "SIDE-" + choice.upper(), choice.title(), "side"
            )
        if choice != "both":
            return AgentResult("Kaunsa side chahiye?")
        n = flags["bundle_quantity"]
        lines = (cart or {}).get("lines", [])
        base = {
            code: next((l["quantity"] for l in lines if l["menu_code"] == code), 0)
            for code in ("SIDE-RAITA", "SIDE-SALAD")
        }
        async with ctx.db.begin_nested():
            for code in base:
                await change(ctx.db, session, code, n, None, "add")
        session.suggestions_offered = {
            **session.suggestions_offered,
            "active": None,
            "last_bundle": {"base": base, "version": session.cart_version},
            "bundle_edit_offer": True,
        }
        return AgentResult(f"✅ {n} raita aur {n} salad add ho gaye!")
    if action == "waiter_change:bundle":
        last = flags.get("last_bundle")
        if not last or last["version"] != session.cart_version:
            return AgentResult("Cart badal gaya hai. Kaunsa item badlein?")
        session.suggestions_offered = {**flags, "quantity_request": {"bundle": True}}
        n = suggested_quantity(session.party_size or 1)
        return AgentResult(
            "Kitne?",
            quick_replies=[
                chip(str(q), f"waiter_qty:bundle:{q}")
                for q in dict.fromkeys([n, min(20, n * 2)])
            ]
            + [chip("Khud batata hoon", "waiter_custom")],
        )
    if request:
        if action == "waiter_custom":
            return AgentResult("Kitne? Number bata dein.")
        qty = None
        if action and (
            match := re.fullmatch(r"waiter_qty:([A-Z0-9-]+|bundle):(\d+)", action)
        ):
            qty = int(match[2])
        elif not action and (n := quantity_word(word)) is not None:
            qty = n
        if qty is not None:
            if not 1 <= qty <= 20:
                return AgentResult("1 se 20 tak quantity bata dein.")
            if request.get("bundle"):
                last = flags.get("last_bundle")
                if not last or last["version"] != session.cart_version:
                    return AgentResult("Cart badal gaya hai. Kaunsa item badlein?")
                async with ctx.db.begin_nested():
                    for code, base in last["base"].items():
                        await change(ctx.db, session, code, base + qty, None, "update")
                reply = f"✅ Raita aur salad ki quantity {qty} kar di."
            else:
                code = request["code"]
                if action and action.split(":")[1] != code:
                    return AgentResult("Pehle quantity bata dein.")
                await change(ctx.db, session, code, qty, None, "add")
                reply = f"✅ {qty} {request['name']} add ho gaya!"
            session.suggestions_offered = {
                **session.suggestions_offered,
                "quantity_request": None,
                "last_bundle": None,
                "bundle_edit_offer": False,
                "active": None,
            }
            return AgentResult(reply)
    return None


async def drink_selections(ctx, text, cart, change):
    """Accept explicit per-person or multiple drink quantities in one reply."""
    guests = ctx.session.party_size or 1
    if guests < 2 or not (cart or {}).get("lines"):
        return None
    word = " ".join(text.casefold().strip(" .!?,").split())
    everyone = re.fullmatch(
        r"(?:sab (?:ke|kay) liye|everyone (?:gets|has)|for everyone) (.+)", word
    )
    parts = re.findall(
        r"(?:^|\s)(\d+|ek|aik|do|teen|char|one|two|three|four)\s+(.+?)(?=\s+(?:\d+|ek|aik|do|teen|char|one|two|three|four)\s+|$)",
        word,
    )
    if not everyone and len(parts) < 2:
        return None
    items = [i for i in await menu_items(ctx) if i.course in {"drink", "dessert"}]
    names = {i.menu_code: i.name for i in items}
    aliases = list(menu_cache.snapshot.aliases if menu_cache.snapshot else ())
    aliases.extend(
        (i.menu_code, alias)
        for i in items
        for alias in (
            ("pani", "water")
            if "mineral water" == i.name.casefold()
            else ("pepsi", "coke", "cola")
            if i.name.casefold() == "soft drink can"
            else ()
        )
    )
    requests = (
        [(guests, everyone[1])]
        if everyone
        else [(quantity_word(n), name) for n, name in parts]
    )
    selected = []
    for n, name in requests:
        codes = cart_edits.matches(name, names, aliases)
        if not n or not 1 <= n <= 20 or len(codes) != 1:
            if (
                not selected
                and not ctx.session.suggestions_offered.get("quantity_request")
                and ctx.session.suggestions_offered.get("active")
                not in {"drink", "dessert"}
            ):
                return None
            return AgentResult(
                "Kaunsi drink ya meetha aur kitna chahiye?",
                quick_replies=[
                    chip("Drinks dikhao", "browse_drinks"),
                    chip("Meetha dikhao", "browse_desserts"),
                ],
            )
        selected.append((codes[0], n))
    async with ctx.db.begin_nested():
        for code, n in selected:
            await change(ctx.db, ctx.session, code, n, None, "add")
    ctx.session.suggestions_offered = {
        **ctx.session.suggestions_offered,
        "active": None,
        "drink": True,
        "quantity_request": None,
    }
    return AgentResult(
        "✅ " + ", ".join(f"{n} {names[c]}" for c, n in selected) + " add ho gaye!"
    )
