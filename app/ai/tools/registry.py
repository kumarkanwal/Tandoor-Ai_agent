"""Tool schemas the LLM sees + a dispatcher that runs them."""

import json
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.retriever import search_documents
from app.ai.tools.branches import list_branches
from app.ai.tools.menu import check_availability, find_menu_items, get_recipe

ToolFunction = Callable[..., Awaitable[Any]]

TOOL_FUNCTIONS: dict[str, ToolFunction] = {
    "search_restaurant_info": search_documents,
    "find_menu_items": find_menu_items,
    "check_availability": check_availability,
    "get_recipe": get_recipe,
    "list_branches": list_branches,
}


def _schema(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOL_SCHEMAS = [
    _schema(
        "search_restaurant_info",
        "Semantic (meaning-based) search over the menu and restaurant profile. Use for "
        "vague requests ('something spicy', 'veg options') and policy questions "
        "(delivery, reservations, payments, discounts, hours).",
        {"query": {"type": "string"}, "limit": {"type": "integer"}},
        ["query"],
    ),
    _schema(
        "find_menu_items",
        "Exact menu lookup with prices. Filter by dish name, category or max price.",
        {
            "name": {"type": "string"},
            "category": {"type": "string"},
            "max_price_pkr": {"type": "number"},
        },
        [],
    ),
    _schema(
        "check_availability",
        "Check if a dish is available at a branch (PECHS or Gulshan).",
        {"item_name": {"type": "string"}, "branch": {"type": "string"}},
        ["item_name"],
    ),
    _schema(
        "get_recipe",
        "Ingredients and quantity per portion for a dish.",
        {"item_name": {"type": "string"}},
        ["item_name"],
    ),
    _schema("list_branches", "Branch names, addresses, hours and seating.", {}, []),
]


async def run_tool(session: AsyncSession, name: str, arguments: str | None) -> str:
    """Run a tool and return JSON. Errors are returned (not raised) so the LLM can recover."""
    function = TOOL_FUNCTIONS.get(name)
    if function is None:
        return json.dumps({"error": f"Unknown tool: {name}"})
    try:
        result = await function(session, **json.loads(arguments or "{}"))
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        return json.dumps({"error": f"{type(exc).__name__}: {exc}"})
    return json.dumps(result or {"result": "No matching records."}, default=str)
