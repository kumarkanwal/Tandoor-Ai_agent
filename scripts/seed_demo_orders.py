"""Create or clear explicitly marked demonstration orders."""

import argparse
import asyncio
import random
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

from app.core.config import get_settings
from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import (
    Branch,
    ChatSession,
    Customer,
    CustomerOrder,
    MenuAvailability,
    MenuItem,
    OrderItem,
    OrderNote,
    OrderStatusHistory,
    SupportTicket,
)
from app.services import business_settings, staff_auth
from app.services.billing import BillLine, calculate_bill


async def main(clear=False):
    rng = random.Random(148)
    try:
        async with get_session_factory()() as db, db.begin():
            demos = list(
                await db.scalars(
                    select(CustomerOrder).where(CustomerOrder.is_demo.is_(True))
                )
            )
            if clear:
                ids = [o.id for o in demos]
                if ids:
                    if await db.scalar(
                        select(SupportTicket.id)
                        .where(SupportTicket.order_id.in_(ids))
                        .limit(1)
                    ) or await db.scalar(
                        select(OrderNote.id).where(OrderNote.order_id.in_(ids)).limit(1)
                    ):
                        raise SystemExit(
                            "Demo orders have staff notes or tickets. Review those before clearing."
                        )

                    for model in (OrderItem, OrderNote, OrderStatusHistory):
                        await db.execute(delete(model).where(model.order_id.in_(ids)))
                    await db.execute(
                        delete(CustomerOrder).where(
                            CustomerOrder.id.in_(ids), CustomerOrder.is_demo.is_(True)
                        )
                    )
                await db.execute(
                    delete(Customer).where(
                        Customer.is_demo.is_(True),
                        ~Customer.id.in_(
                            select(CustomerOrder.customer_id).where(
                                CustomerOrder.customer_id.is_not(None)
                            )
                        ),
                        ~Customer.id.in_(
                            select(ChatSession.customer_id).where(
                                ChatSession.customer_id.is_not(None)
                            )
                        ),
                    )
                )
                staff_auth.audit(
                    db, None, "clear_demo", "orders", details={"count": len(ids)}
                )
                print("Cleared", len(ids), "demo orders.")
                return
            if demos:
                print("Demo orders already exist. Use --clear before reseeding.")
                return
            await business_settings.refresh(db)
            branches = list(
                await db.scalars(select(Branch).where(Branch.is_active.is_(True)))
            )
            items = list(
                await db.scalars(
                    select(MenuItem).where(
                        MenuItem.is_active.is_(True),
                        MenuItem.price_pkr.is_not(None),
                        MenuItem.course.in_(["main", "starter", "drink", "side"]),
                    )
                )
            )
            if not branches or len(items) < 3:
                raise SystemExit("Active branches and priced menu items required.")
            customers = []
            for i in range(1, 1000):
                phone = f"+923000000{i:03d}"
                if await db.scalar(select(Customer.id).where(Customer.phone == phone)):
                    continue
                c = Customer(
                    name=f"Demo Guest {len(customers) + 1:02d}",
                    phone=phone,
                    is_demo=True,
                )
                db.add(c)
                await db.flush()
                customers.append(c)
                if len(customers) == 30:
                    break
            if len(customers) < 30:
                raise SystemExit("Not enough unused demo phone numbers.")
            availability = {
                (a.branch_id, a.menu_item_id)
                for a in await db.scalars(
                    select(MenuAvailability).where(
                        MenuAvailability.is_available.is_(True)
                    )
                )
            }
            now = datetime.now(UTC)
            local = ZoneInfo("Asia/Karachi")
            for i in range(300):
                b = rng.choice(branches)
                c = rng.choice(customers)
                # More weekend orders, with lunch and dinner peaks.
                for attempt in range(30):
                    day = (now - timedelta(days=rng.randrange(30))).astimezone(local)
                    if day.weekday() >= 5 or rng.random() < 0.7:
                        break
                hour = rng.choice([12, 13, 14, 18, 19, 20, 20, 21, 21, 22])
                placed = day.replace(
                    hour=hour,
                    minute=rng.randrange(60),
                    second=rng.randrange(60),
                    microsecond=0,
                ).astimezone(UTC)
                if placed > now:
                    placed = now - timedelta(minutes=rng.randrange(1, 180))
                available = [m for m in items if (b.id, m.id) in availability]
                if not available:
                    raise SystemExit("No available dishes for branch.")
                picked = rng.sample(
                    available, rng.randrange(1, min(5, len(available)) + 1)
                )
                quantities = [rng.choice([1, 1, 1, 2]) for _ in picked]
                kind = rng.choice(["dine_in", "dine_in", "takeaway", "delivery"])
                bill = calculate_bill(
                    [
                        BillLine(unit_price=m.price_pkr, quantity=n)
                        for m, n in zip(picked, quantities, strict=True)
                    ],
                    kind,
                    get_settings(),
                )
                status = rng.choice(
                    ["completed"] * 12
                    + [
                        "cancelled",
                        "placed",
                        "accepted",
                        "preparing",
                        "ready",
                        "served",
                        "picked_up",
                        "out_for_delivery",
                        "delivered",
                    ]
                )
                order = CustomerOrder(
                    reference=f"DEMO-{i + 1:06d}",
                    order_number=f"DEMO-{i + 1:06d}",
                    branch_id=b.id,
                    customer_id=c.id,
                    customer_name=c.name,
                    phone=c.phone,
                    fulfillment=kind,
                    order_type=kind,
                    status=status,
                    is_demo=True,
                    placed_at=placed,
                    created_at=placed,
                    updated_at=placed,
                    subtotal=bill.subtotal,
                    gst_rate=bill.gst_rate,
                    gst_amount=bill.gst_amount,
                    delivery_fee=bill.delivery_fee,
                    total_pkr=bill.total,
                    special_instructions="DEMO - DO NOT FULFILL",
                    payment_method="cash_on_delivery"
                    if kind == "delivery"
                    else "pay_at_counter",
                )
                db.add(order)
                await db.flush()
                for m, n in zip(picked, quantities, strict=True):
                    db.add(
                        OrderItem(
                            order_id=order.id,
                            menu_item_id=m.id,
                            item_name=m.name,
                            unit_price=m.price_pkr,
                            quantity=n,
                            line_total=m.price_pkr * n,
                        )
                    )
                db.add(
                    OrderStatusHistory(
                        order_id=order.id, to_status=status, changed_by="demo"
                    )
                )
            staff_auth.audit(db, None, "seed_demo", "orders", details={"count": 300})
            print("Created 300 demo orders.")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--clear", action="store_true")
    asyncio.run(main(p.parse_args().clear))
