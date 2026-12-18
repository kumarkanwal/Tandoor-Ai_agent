"""Tool schemas the LLM sees + a dispatcher that runs them."""

import json
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.retriever import search_documents
from app.ai.tools import session_tools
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


SESSION_FUNCTIONS = {
    name: getattr(session_tools, name)
    for name in (
        "search_menu",
        "get_menu_item",
        "get_featured_items",
        "get_pairings",
        "check_serving",
        "set_order_details",
        "add_to_cart",
        "update_cart_item",
        "remove_from_cart",
        "view_cart",
        "record_suggestion",
        "set_customer_details",
        "review_order",
        "place_order",
        "get_order_status",
        "cancel_order",
        "create_support_ticket",
    )
}
_STRING = {"type": "string"}
_INTEGER = {"type": "integer"}
SESSION_SCHEMAS = [
    _schema(
        "search_menu",
        "Search the available menu.",
        {
            "query": _STRING,
            "max_price_pkr": {"type": "number"},
            "min_spice": _INTEGER,
            "vegetarian": {"type": "boolean"},
            "course": _STRING,
        },
        ["query"],
    ),
    _schema(
        "get_menu_item",
        "Get menu item details and ingredient names.",
        {"name": _STRING},
        ["name"],
    ),
    _schema("get_featured_items", "Find featured dishes.", {"course": _STRING}, []),
    _schema("get_pairings", "Find available pairings.", {"item": _STRING}, ["item"]),
    _schema(
        "check_serving",
        "Check quantity against party size.",
        {"item": _STRING, "quantity": _INTEGER, "party_size": _INTEGER},
        ["item", "quantity"],
    ),
    _schema(
        "set_order_details",
        "Set branch, order type, party size or scheduled time.",
        {
            "order_type": {
                "type": "string",
                "enum": ["dine_in", "takeaway", "delivery"],
                "description": (
                    "dine-in / dine in / table par = dine_in; "
                    "takeaway / take away / pickup / le jayenge = takeaway; "
                    "delivery / ghar par = delivery."
                ),
            },
            "branch": _STRING,
            "party_size": _INTEGER,
            "scheduled_for": _STRING,
        },
        [],
    ),
    _schema(
        "add_to_cart",
        "Add an available item to the cart.",
        {"item": _STRING, "quantity": _INTEGER, "note": _STRING},
        ["item", "quantity"],
    ),
    _schema(
        "update_cart_item",
        "Set cart quantity; zero removes it.",
        {"item": _STRING, "quantity": _INTEGER, "note": _STRING},
        ["item"],
    ),
    _schema("remove_from_cart", "Remove an item.", {"item": _STRING}, ["item"]),
    _schema("view_cart", "Get the authoritative cart and bill.", {}, []),
    _schema(
        "record_suggestion",
        "Record whether a suggestion was accepted.",
        {"kind": _STRING, "accepted": {"type": "boolean"}},
        ["kind", "accepted"],
    ),
    _schema(
        "set_customer_details",
        "Set customer contact and delivery details.",
        {
            "name": _STRING,
            "phone": _STRING,
            "delivery_address": _STRING,
            "landmark": _STRING,
            "special_instructions": _STRING,
        },
        [],
    ),
    _schema(
        "review_order",
        "Validate the order and return its final bill for explicit confirmation.",
        {},
        [],
    ),
    _schema(
        "place_order",
        "Place only after the guest explicitly confirms the latest review.",
        {"confirmation_token": _STRING},
        ["confirmation_token"],
    ),
    _schema(
        "get_order_status",
        "Check order status using both order number and phone.",
        {"order_number": _STRING, "phone": _STRING},
        ["order_number", "phone"],
    ),
    _schema(
        "cancel_order",
        "Cancel a placed order or request staff help for a later order.",
        {"order_number": _STRING, "phone": _STRING, "reason": _STRING},
        ["order_number", "phone", "reason"],
    ),
    _schema(
        "create_support_ticket",
        "Record a complaint, feedback, staff help or bulk order request.",
        {"type": _STRING, "message": _STRING, "order_number": _STRING},
        ["type", "message"],
    ),
    *[
        schema
        for schema in TOOL_SCHEMAS
        if schema["function"]["name"] in {"search_restaurant_info", "list_branches"}
    ],
]


async def run_session_tool(
    ctx: session_tools.ToolContext, name: str, arguments: str | None
) -> str:
    try:
        params = json.loads(arguments or "{}")
        from app.core.timing import measure

        if ctx.clarify_only and name in {
            "add_to_cart",
            "update_cart_item",
            "remove_from_cart",
            "clear_cart",
            "place_order",
        }:
            raise ValueError("Ask for an explicit cart instruction first.")
        with measure("tool"):
            async with ctx.db.begin_nested():
                if name in SESSION_FUNCTIONS:
                    result = await SESSION_FUNCTIONS[name](ctx, **params)
                elif name in {"search_restaurant_info", "list_branches"}:
                    result = await TOOL_FUNCTIONS[name](ctx.db, **params)
                else:
                    raise ValueError("Unknown tool")
        return json.dumps(result, default=str)
    except (ValueError, TypeError) as exc:
        return json.dumps({"error": str(exc)})
