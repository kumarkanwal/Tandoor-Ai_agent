"""Opt-in Singapore demo exercise. Creates sessions and one fictional order."""

import asyncio
import sys
from unittest.mock import patch
from uuid import uuid4

from fastapi import BackgroundTasks

from app.api.v1.routes.chat_sessions import MessageIn, create, message
from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.services import menu_cache


async def exercise():
    factory = get_session_factory()

    async def start():
        async with factory() as db:
            data = await create(db)
        print("Greeting", data["greeting"])
        return data["session_id"], data["quick_replies"]

    async def turn(text, action=None):
        nonlocal chips
        if action and not action.startswith("add_item:"):
            text = next(c["label"] for c in chips if c["action"] == action)
        async with factory() as db:
            tasks = BackgroundTasks()
            data = await message(
                sid,
                MessageIn(message=text, action=action, client_message_id=str(uuid4())),
                db,
                tasks,
            )
            await tasks()
        chips = data["quick_replies"]
        print(
            text if "0300" not in text else "[demo name and phone]",
            "→",
            data["reply"],
            "|",
            ", ".join(c["label"] for c in chips),
        )
        assert chips and "apologies" not in data["reply"].lower()
        return data

    await menu_cache.refresh()
    if "benchmark" in sys.argv:
        from app.ai.router import warm_intents

        await warm_intents()
        for _ in range(5):
            sid, chips = await start()
            await turn("", "browse_featured")
            await turn("spicy please")
            await turn("Can you welcome me in one short sentence?")
        return
    with patch(
        "app.services.chat_sessions.run_agent",
        side_effect=AssertionError("unexpected LLM call"),
    ) as agent:
        sid, chips = await start()
        famous = await turn("", "browse_featured")
        for name in ("Chicken Malai Boti", "Chicken Tikka"):
            code = next(
                i["menu_code"] for i in famous["suggested_items"] if i["name"] == name
            )
            await turn("Add 1 " + name, "add_item:" + code)
        assert "DHA mein branch nahi hai" in (await turn("Select DHA branch"))["reply"]
        await turn("", "set_branch:UTG-KHI-001")
        assert "PECHS" in (await turn("which branch did I select?"))[
            "reply"
        ].upper().replace(".", "")
        assert len((await turn("", "set_order_type:dine_in"))["cart"]["lines"]) == 2

        sid, chips = await start()
        spicy = await turn("", "browse_spicy")
        item = next(i for i in spicy["suggested_items"] if i["course"] == "main")
        await turn("Add 1 " + item["name"], "add_item:" + item["menu_code"])
        for action in (
            "set_order_type:dine_in",
            "set_branch:UTG-KHI-001",
            "set_party_size:2",
            "share_mode:share",
            "accept_pairing",
            "decline_suggestion:starter",
            "decline_suggestion:drink",
            "done_adding",
        ):
            await turn("", action)
        await turn("Demo Guest, 03009998765")
        assert (await turn("", "confirm_order"))["order"]["status"] == "placed"
        agent.assert_not_called()


async def main():
    try:
        await exercise()
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
