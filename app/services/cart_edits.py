"""Interpret explicit quantity corrections before menu discovery."""

import re
from difflib import SequenceMatcher

from sqlalchemy import select

from app.ai.agent import AgentResult
from app.models import MenuAlias, MenuItem
from app.services import menu_cache

NUM = {
    "ek": 1,
    "aik": 1,
    "one": 1,
    "do": 2,
    "two": 2,
    "teen": 3,
    "three": 3,
    "char": 4,
    "chaar": 4,
    "four": 4,
    "paanch": 5,
    "panch": 5,
    "five": 5,
}


def parse(text):
    s = " ".join(re.findall(r"\w+", text.casefold()))
    if re.search(
        r"\b(log|people|guests|phone|branch|order|party)\b", s
    ) or s.startswith("add "):
        return
    if re.match(r"^(how|why|what|who|kitna|kitne) ", s):
        return
    for pattern, reverse in [
        (r" ki jagah | instead of | ke bajaye ", " instead of " in s),
        (r" with | ko badal ke | for ", False),
    ]:
        if (
            reverse
            or "jagah" in s
            or "bajaye" in s
            or re.match("replace |change |swap |badal ", s)
        ):
            pair = re.split(pattern, re.sub(r"^(replace|change|swap|badal) ", "", s))
            if len(pair) == 2:
                a, b = pair[::-1] if reverse else pair
                return ("swap", a, 0, re.sub(r" (kar do|de do|chahiye)$", "", b))
    if not re.search(
        r"\b(remove|hata|nikal|cancel|only|just|sirf|bas|reduce|kam|zyada|increase|decrease|change|badal|instead|aur|more|hi|kar do|to \d+|add)\b",
        s,
    ):
        return
    cleaned = re.sub(
        r"\b(kar do|hata do|nikal do|badal do|add karo|kar dein)\b", " ", s
    )
    tokens = cleaned.split()
    nums = [
        int(t) if t.isdecimal() else NUM[t] for t in tokens if t.isdecimal() or t in NUM
    ]
    op = "set"
    if re.search(r"\b(remove|hata|nikal|cancel)\b", s):
        op = "remove"
    elif re.search(r"\b(add|aur|more|increase|zyada)\b", s) and " to " not in s:
        op = "plus"
    elif (
        re.search(r"\b(kam|decrease|reduce)\b", s)
        and " to " not in s
        and (" by " in s or not nums or "kam" in s)
    ):
        op = "minus"
    if not nums and op == "set" and not re.search(r"\b(change|badal|reduce)\b", s):
        return
    if "aur" in tokens and not nums and "add" not in tokens:
        return
    ignored = {
        "we",
        "i",
        "want",
        "would",
        "like",
        "please",
        "the",
        "a",
        "my",
        "for",
        "only",
        "just",
        "sirf",
        "bas",
        "reduce",
        "kam",
        "zyada",
        "increase",
        "decrease",
        "remove",
        "hata",
        "nikal",
        "cancel",
        "change",
        "badal",
        "aur",
        "more",
        "add",
        "bhi",
        "hi",
        "chahiye",
        "chahiya",
        "chahye",
        "chahie",
        "nahi",
        "nahin",
        "no",
        "to",
        "by",
        "ko",
        "ka",
        "karo",
        "kar",
        "quantity",
        "instead",
        "from",
        "cart",
        "mujhe",
    }
    name = " ".join(
        t for t in tokens if not t.isdecimal() and t not in NUM and t not in ignored
    )
    return (
        op,
        name,
        (nums[0] if len(nums) == 1 else 1 if not nums and op != "set" else None),
        "",
    )


def matches(name, names, aliases):
    if name in names:
        return [name]
    if not name:
        return []
    scores = {}
    for code, label in [*names.items(), *aliases]:
        if code not in names:
            continue
        label = " ".join(re.findall(r"\w+", label.casefold()))
        score = (
            1
            if name == label
            else 0.96
            if f" {name} " in f" {label} "
            else SequenceMatcher(None, name, label).ratio()
        )
        if score >= 0.83:
            scores[code] = max(score, scores.get(code, 0))
    return [c for c in scores if scores[c] == max(scores.values())]


async def edit(ctx, request, cart, change, *, serving_accepted=False):
    session = ctx.session
    en = session.language == "en"
    flags = dict(session.suggestions_offered)
    op, name, n, target = request
    lines = {i["menu_code"]: i for i in cart["lines"]}
    names = {c: i["name"] for c, i in lines.items()}
    snap = menu_cache.snapshot
    aliases = (
        []
        if not lines
        else snap.aliases
        if snap
        else [(a.menu_code, a.phrase) for a in await ctx.db.scalars(select(MenuAlias))]
    )
    choices = (
        matches(name, names, aliases)
        if name
        else ([flags["last_edit"]] if flags.get("last_edit") in lines else list(names))
    )

    def clarify(options, question=None, replacing=False):
        session.suggestions_offered = {
            **flags,
            "edit_request": list(request),
            "edit_options": list(options),
            "replacing": replacing,
        }
        return AgentResult(
            question
            or (
                "Which cart item do you mean?"
                if en
                else "Cart mein kis item ki baat kar rahe hain?"
            ),
            quick_replies=[
                {"label": label, "action": "edit_item:" + c}
                for c, label in list(options.items())[:8]
            ]
            or [{"label": "Menu", "action": "browse_menu"}],
        )

    if not choices and name and snap:
        menu = {i.menu_code: i.name for i in snap.for_branch(session.branch_id)}
        found = matches(name, menu, aliases)
        if len(found) == 1 and found[0] not in lines:
            label = menu[found[0]]
            return clarify(
                names,
                f"{label} isn’t in the cart. Which item do you mean?"
                if en
                else f"{label} cart mein nahi hai. Kaunsa item badlein?",
            )
    if len(choices) != 1:
        return clarify({c: names[c] for c in choices} or names)
    code = choices[0]
    old = lines[code]["quantity"]
    if op == "swap":
        items = (
            snap.for_branch(session.branch_id)
            if snap
            else await ctx.db.scalars(
                select(MenuItem).where(MenuItem.is_active.is_(True))
            )
        )
        menu = {i.menu_code: i.name for i in items}
        replacements = matches(target, menu, aliases)
        if len(replacements) != 1 or replacements[0] == code:
            return clarify(
                {c: menu[c] for c in replacements if c != code},
                "Which replacement would you like?" if en else "Is ki jagah kya lenge?",
                True,
            )
        async with ctx.db.begin_nested():
            await change(ctx.db, session, replacements[0], old, None, "add")
            await change(ctx.db, session, code, 0, None, "update")
        message = f"{names[code]} → {menu[replacements[0]]}"
        code = replacements[0]
    else:
        qty = (
            0
            if op == "remove"
            else None
            if n is None
            else {"set": n, "plus": old + n, "minus": old - n}[op]
        )
        if qty is None or not 0 <= qty <= 20:
            return AgentResult(
                "Choose a quantity (1–20)." if en else "Kitne chahiye? (1–20)",
                quick_replies=[
                    {"label": str(k), "action": f"edit_qty:{code}:{k}"}
                    for k in range(1, 6)
                ],
            )
        await change(ctx.db, session, code, qty, None, "update")
        message = (
            f"{names[code]} is now {qty}." if en else f"{names[code]} ab {qty} hai."
        )
    if active := flags.get("active"):
        flags[active] = False
    session.suggestions_offered = {
        **flags,
        "active": None,
        "last_edit": code,
        "edit_request": None,
        "edited": not serving_accepted,
    }
    return AgentResult("✅ " + message)
