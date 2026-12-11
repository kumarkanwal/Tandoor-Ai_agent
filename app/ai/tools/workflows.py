"""Customer workflow tools. Order confirmation is handled by the chat endpoint."""

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Branch,
    Complaint,
    CustomerOrder,
    CustomerOrderItem,
    MenuAvailability,
    MenuItem,
)


async def prepare_order(
    session: AsyncSession,
    branch: str,
    items: list[dict],
    customer_name: str,
    phone: str,
    fulfillment: str,
    address: str = "",
) -> dict:
    if not all(
        isinstance(value, str) and value.strip()
        for value in (branch, customer_name, phone, fulfillment)
    ):
        raise ValueError("Branch, name, phone and fulfillment are required.")
    if len(customer_name) > 120 or len(phone) > 30 or len(address) > 300:
        raise ValueError("Customer details are too long.")
    fulfillment = fulfillment.strip().lower()
    if fulfillment not in ("pickup", "delivery") or (
        fulfillment == "delivery" and not address.strip()
    ):
        raise ValueError("Choose pickup or delivery; delivery requires an address.")
    branches = list(
        await session.scalars(
            select(Branch)
            .where(
                Branch.is_active.is_(True),
                or_(
                    Branch.branch_code.ilike(branch.strip()),
                    Branch.name.ilike(f"%{branch.strip()}%"),
                ),
            )
            .limit(2)
        )
    )
    if len(branches) != 1:
        raise ValueError("Branch not found or ambiguous; specify the branch code.")
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        raise ValueError("Provide between 1 and 20 items.")
    result, total = [], Decimal(0)
    for entry in items:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("menu_code"), str)
            or type(entry.get("quantity")) is not int
            or not 1 <= entry["quantity"] <= 50
        ):
            raise ValueError("Each item needs a menu code and a quantity from 1 to 50.")
        row = (
            await session.execute(
                select(MenuItem, MenuAvailability.is_available)
                .join(MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id)
                .where(
                    MenuItem.menu_code == entry["menu_code"],
                    MenuItem.is_active.is_(True),
                    MenuAvailability.branch_id == branches[0].id,
                )
            )
        ).first()
        if not row or row[1] is not True or row[0].price_pkr is None:
            raise ValueError(
                f"Item {entry['menu_code']} is unavailable or has no price at this branch."
            )
        item, quantity = row[0], entry["quantity"]
        total += item.price_pkr * quantity
        result.append(
            {
                "menu_code": item.menu_code,
                "name": item.name,
                "quantity": quantity,
                "price_pkr": str(item.price_pkr),
            }
        )
    return {
        "branch": branches[0].branch_code,
        "customer_name": customer_name.strip(),
        "phone": phone.strip(),
        "fulfillment": fulfillment,
        "address": address.strip(),
        "items": result,
        "total_pkr": str(total),
    }


async def place_order(session: AsyncSession, draft: dict) -> dict:
    # Recheck prices and availability after confirmation; never silently charge a changed price.
    current = await prepare_order(
        session,
        draft["branch"],
        draft["items"],
        draft["customer_name"],
        draft["phone"],
        draft["fulfillment"],
        draft["address"],
    )
    if current != draft:
        raise ValueError(
            "The menu or price changed. Please review a new order before confirming."
        )
    branch = await session.scalar(
        select(Branch).where(Branch.branch_code == draft["branch"])
    )
    order = CustomerOrder(
        reference=f"ORD-{uuid4().hex.upper()}",
        branch_id=branch.id,
        customer_name=draft["customer_name"],
        phone=draft["phone"],
        fulfillment=draft["fulfillment"],
        address=draft["address"] or None,
        total_pkr=Decimal(draft["total_pkr"]),
    )
    session.add(order)
    await session.flush()
    for item in draft["items"]:
        menu_item = await session.scalar(
            select(MenuItem).where(MenuItem.menu_code == item["menu_code"])
        )
        session.add(
            CustomerOrderItem(
                order_id=order.id,
                menu_item_id=menu_item.id,
                item_name=item["name"],
                quantity=item["quantity"],
                unit_price_pkr=Decimal(item["price_pkr"]),
            )
        )
    await session.commit()
    return {
        "reference": order.reference,
        "status": order.status,
        "total_pkr": str(order.total_pkr),
    }


async def get_order_status(session: AsyncSession, reference: str) -> dict:
    order = await session.scalar(
        select(CustomerOrder).where(
            CustomerOrder.reference == reference.strip().upper()
        )
    )
    if not order:
        return {"result": "Order not found."}
    return {"reference": order.reference, "status": order.status}


async def record_complaint(
    session: AsyncSession,
    description: str,
    contact: str = "",
    order_reference: str = "",
) -> dict:
    if (
        not isinstance(description, str)
        or not description.strip()
        or len(description) > 2000
        or len(contact) > 120
        or len(order_reference) > 64
    ):
        raise ValueError(
            "A complaint description is required; please keep details within the allowed length."
        )
    complaint = Complaint(
        reference=f"CMP-{uuid4().hex.upper()}",
        description=description.strip(),
        contact=contact.strip() or None,
        order_reference=order_reference.strip().upper() or None,
    )
    session.add(complaint)
    await session.commit()
    return {
        "reference": complaint.reference,
        "status": complaint.status,
        "note": "Recorded for staff review; no notification was sent.",
    }


async def recommend_items(
    session: AsyncSession, item_code: str, branch: str, mode: str
) -> list[dict]:
    if mode not in ("alternative", "pairing"):
        raise ValueError("mode must be alternative or pairing")
    item = await session.scalar(
        select(MenuItem).where(
            MenuItem.menu_code == item_code, MenuItem.is_active.is_(True)
        )
    )
    if not item:
        raise ValueError("Menu item not found; look up its code first.")
    branches = list(
        await session.scalars(
            select(Branch)
            .where(
                Branch.is_active.is_(True),
                or_(
                    Branch.branch_code.ilike(branch.strip()),
                    Branch.name.ilike(f"%{branch.strip()}%"),
                ),
            )
            .limit(2)
        )
    )
    if len(branches) != 1:
        raise ValueError("Branch not found or ambiguous.")
    statement = (
        select(MenuItem)
        .join(MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id)
        .where(
            MenuAvailability.branch_id == branches[0].id,
            MenuAvailability.is_available.is_(True),
            MenuItem.is_active.is_(True),
            MenuItem.id != item.id,
            MenuItem.price_pkr.is_not(None),
        )
    )
    if mode == "alternative":
        if any(
            term in item.name.lower() for term in ("biryani", "rice", "pulao", "pilaf")
        ):
            statement = statement.where(
                or_(
                    *(
                        MenuItem.name.ilike(f"%{term}%")
                        for term in ("biryani", "rice", "pulao", "pilaf")
                    )
                )
            )
        elif item.category:
            statement = statement.where(MenuItem.category == item.category)
        else:
            return []
    else:
        # These are candidate sides/drinks, not verified pairings.
        statement = statement.where(
            or_(
                *(
                    MenuItem.category.ilike(f"%{term}%")
                    for term in ("drink", "beverage", "side", "raita", "salad")
                ),
                *(MenuItem.name.ilike(f"%{term}%") for term in ("raita", "salad")),
            )
        )
    rows = await session.scalars(statement.order_by(MenuItem.name).limit(10))
    return [
        {
            "code": row.menu_code,
            "name": row.name,
            "category": row.category,
            "price_pkr": str(row.price_pkr),
            "description": row.description,
        }
        for row in rows
    ]
