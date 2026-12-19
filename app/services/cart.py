"""Session-scoped cart operations and previews."""

from dataclasses import asdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import CartItem, ChatSession, MenuAlias, MenuAvailability, MenuItem
from app.services.billing import BillLine, calculate_bill


class CartError(ValueError):
    pass


async def resolve_item(
    db: AsyncSession, name: str, branch_id: int | None = None, active_only: bool = True
) -> MenuItem:
    name = name.strip()
    aliases = select(MenuAlias.menu_code).where(
        func.lower(MenuAlias.phrase) == name.casefold()
    )
    matches = (
        MenuItem.name.ilike(f"%{name}%")
        | MenuItem.menu_code.ilike(f"%{name}%")
        | MenuItem.menu_code.in_(aliases)
    )
    query = select(MenuItem).where(matches)
    if active_only:
        query = query.where(MenuItem.is_active.is_(True))
    if branch_id is not None:
        query = query.join(
            MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id
        ).where(
            MenuAvailability.branch_id == branch_id,
            MenuAvailability.is_available.is_(True),
        )
    items = list((await db.scalars(query.limit(20))).all())
    exact = [
        item
        for item in items
        if item.name.casefold() == name.casefold()
        or item.menu_code.casefold() == name.casefold()
    ]
    if len(exact) == 1:
        return exact[0]
    if not items and branch_id is not None and active_only:
        original = await db.scalar(
            select(MenuItem)
            .where(
                MenuItem.is_active.is_(True),
                matches,
            )
            .limit(1)
        )
        if original is not None and original.course:
            alternatives = list(
                (
                    await db.scalars(
                        select(MenuItem)
                        .join(
                            MenuAvailability,
                            MenuAvailability.menu_item_id == MenuItem.id,
                        )
                        .where(
                            MenuItem.is_active.is_(True),
                            MenuItem.course == original.course,
                            MenuItem.id != original.id,
                            MenuAvailability.branch_id == branch_id,
                            MenuAvailability.is_available.is_(True),
                        )
                        .order_by(MenuItem.name)
                        .limit(3)
                    )
                ).all()
            )
            if alternatives:
                choices = ", ".join(
                    f"{item.name} (PKR {item.price_pkr})" for item in alternatives
                )
                raise CartError(
                    f"That item is unavailable at this branch. Available alternatives: {choices}."
                )
    if len(items) != 1:
        choices = ", ".join(f"{i.name} (PKR {i.price_pkr})" for i in items)
        raise CartError(
            f"Please choose: {choices}"
            if choices
            else "No matching available item found."
        )
    return items[0]


async def view_cart(db: AsyncSession, session: ChatSession, settings: Settings) -> dict:
    rows = (
        await db.execute(
            select(CartItem, MenuItem)
            .join(MenuItem, MenuItem.id == CartItem.menu_item_id)
            .where(CartItem.session_id == session.id)
            .order_by(CartItem.id)
        )
    ).all()
    return cart_snapshot(rows, session, settings)


def cart_snapshot(rows, session, settings):
    lines = [
        {
            "menu_item_id": item.id,
            "name": item.name,
            "quantity": cart.quantity,
            "unit_price": item.price_pkr,
            "line_total": item.price_pkr * cart.quantity
            if item.price_pkr is not None
            else None,
            "note": cart.note,
            "menu_code": item.menu_code,
            "image_url": item.image_url,
            "serves_persons": item.serves_persons,
            "course": item.course,
        }
        for cart, item in rows
    ]
    if any(row[1].price_pkr is None for row in rows):
        raise CartError("A cart item has no price; please ask staff for help.")
    bill = calculate_bill(
        [
            BillLine(unit_price=item.price_pkr, quantity=cart.quantity)
            for cart, item in rows
        ],
        session.order_type,
        settings,
    )
    return {"lines": lines, "bill": asdict(bill)}


async def change_cart(
    db: AsyncSession,
    session: ChatSession,
    name: str,
    quantity: int,
    note: str | None,
    mode: str,
) -> dict:
    if not session.branch_id:
        raise CartError("Please choose a branch first.")
    if mode == "add" and not session.order_type:
        raise CartError("Please choose an order type first.")
    if (
        type(quantity) is not int
        or quantity < 0
        or quantity > 20
        or (mode == "add" and quantity == 0)
    ):
        raise CartError(
            "Please choose a quantity from 1 to 20 per item; for larger orders ask staff."
        )
    item = await resolve_item(
        db,
        name,
        session.branch_id if mode == "add" else None,
        active_only=mode == "add",
    )
    if item.price_pkr is None and quantity != 0:
        raise CartError("This item's price is unavailable.")
    row = await db.scalar(
        select(CartItem).where(
            CartItem.session_id == session.id, CartItem.menu_item_id == item.id
        )
    )
    if mode != "add" and row is None:
        raise CartError("That item is not in the cart.")
    if mode != "add" and quantity > 0:
        await resolve_item(db, item.menu_code, session.branch_id)
    new_quantity = quantity + (row.quantity if row and mode == "add" else 0)
    if new_quantity > 20:
        raise CartError("The maximum is 20 per item; for larger orders ask staff.")
    if new_quantity == 0:
        if row is None:
            raise CartError("That item is not in the cart.")
        await db.delete(row)
    elif row:
        row.quantity = new_quantity
        if note is not None:
            row.note = note
    else:
        db.add(
            CartItem(
                session_id=session.id,
                menu_item_id=item.id,
                quantity=new_quantity,
                note=note,
            )
        )
    session.cart_version += 1
    await db.flush()
    return {"item": item.name, "quantity": new_quantity}
