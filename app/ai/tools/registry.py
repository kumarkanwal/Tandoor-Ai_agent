"""Tool schemas the LLM sees + a dispatcher that runs them."""

import json
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.retriever import search_documents
from app.ai.tools.branches import list_branches
from app.ai.tools.menu import check_availability, find_menu_items, get_recipe
from app.ai.tools.workflows import (
    get_order_status,
    prepare_order,
    recommend_items,
    record_complaint,
)

ToolFunction = Callable[..., Awaitable[Any]]

TOOL_FUNCTIONS: dict[str, ToolFunction] = {
    "search_restaurant_info": search_documents,
    "find_menu_items": find_menu_items,
    "check_availability": check_availability,
    "get_recipe": get_recipe,
    "list_branches": list_branches,
    "prepare_order": prepare_order,
    "get_order_status": get_order_status,
    "record_complaint": record_complaint,
    "recommend_items": recommend_items,
}


def _schema(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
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
        "Ingredient names for a dish.",
        {"item_name": {"type": "string"}},
        ["item_name"],
    ),
    _schema("list_branches", "Branch names, addresses, hours and seating.", {}, []),
    _schema(
        "prepare_order",
        "Prepare a pickup or delivery order for customer review. Never claim an order is placed by this tool. Ask the customer to reply exactly CONFIRM ORDER to place it.",
        {
            "branch": {"type": "string"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "menu_code": {"type": "string"},
                        "quantity": {"type": "integer"},
                    },
                    "required": ["menu_code", "quantity"],
                },
            },
            "customer_name": {"type": "string"},
            "phone": {"type": "string"},
            "fulfillment": {"type": "string", "enum": ["pickup", "delivery"]},
            "address": {"type": "string"},
        },
        ["branch", "items", "customer_name", "phone", "fulfillment"],
    ),
    _schema(
        "get_order_status",
        "Look up the stored status of an order by its full reference.",
        {"reference": {"type": "string"}},
        ["reference"],
    ),
    _schema(
        "record_complaint",
        "Record a complaint when the customer asks to submit it. This does not notify staff.",
        {
            "description": {"type": "string"},
            "contact": {"type": "string"},
            "order_reference": {"type": "string"},
        },
        ["description"],
    ),
    _schema(
        "recommend_items",
        "Find available candidates at a branch: alternatives share a category; pairings are possible sides or drinks. Respect customer preferences and do not claim guaranteed suitability.",
        {
            "item_code": {"type": "string"},
            "branch": {"type": "string"},
            "mode": {"type": "string", "enum": ["alternative", "pairing"]},
        },
        ["item_code", "branch", "mode"],
    ),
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
