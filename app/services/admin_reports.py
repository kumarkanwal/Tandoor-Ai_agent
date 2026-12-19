"""Report calculations in restaurant local time."""

from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

PKT = ZoneInfo("Asia/Karachi")


def summarize(orders, lines, start, end):
    # Date bounds are inclusive in the restaurant's timezone.
    days = (end - start).days + 1
    previous = start - timedelta(days=days)

    def local(o):
        return (o.placed_at or o.created_at).astimezone(PKT)

    current = [o for o in orders if start <= local(o).date() <= end]
    prior = [o for o in orders if previous <= local(o).date() < start]

    def revenue(rows):
        return sum(
            (Decimal(o.total_pkr) for o in rows if o.status != "cancelled"), Decimal(0)
        )

    rev, old = revenue(current), revenue(prior)
    by_day = {str(start + timedelta(days=i)): Decimal(0) for i in range(days)}
    types, branches, hours = Counter(), Counter(), Counter()
    for o in current:
        dt = local(o)
        types[o.order_type or o.fulfillment] += 1
        hours[dt.hour] += 1
        if o.status != "cancelled":
            by_day[str(dt.date())] += Decimal(o.total_pkr)
            branches[o.branch_id] += Decimal(o.total_pkr)
    qty, amount = Counter(), defaultdict(Decimal)
    ids = {o.id for o in current if o.status != "cancelled"}
    for l in lines:
        if l.order_id in ids:
            qty[l.item_name] += l.quantity
            amount[l.item_name] += Decimal(l.line_total)

    for key, value in list(by_day.items()):
        rows = [
            o
            for o in current
            if str(local(o).date()) == key and o.status != "cancelled"
        ]
        by_day[key] = {
            "day": key,
            "revenue": value,
            "orders": len(rows),
            "average": value / len(rows) if rows else Decimal(0),
            "active_chats": 0,
        }

    def change(a, b):
        return round(float((a - b) * 100 / b), 1) if b else None

    return {
        "revenue": rev,
        "orders": len(current),
        "average": rev / len([o for o in current if o.status != "cancelled"])
        if any(o.status != "cancelled" for o in current)
        else Decimal(0),
        "cancelled": sum(o.status == "cancelled" for o in current),
        "by_day": list(by_day.values()),
        "by_type": [{"type": k, "count": v} for k, v in types.items()],
        "by_branch": [{"branch_id": k, "revenue": v} for k, v in branches.items()],
        "by_hour": [{"hour": h, "count": hours[h]} for h in range(24)],
        "top_quantity": [
            {"name": k, "quantity": v, "revenue": amount[k]}
            for k, v in qty.most_common(10)
        ],
        "top_revenue": [
            {"name": k, "quantity": qty[k], "revenue": v}
            for k, v in sorted(amount.items(), key=lambda x: -x[1])[:10]
        ],
        "comparison": {
            "revenue": change(rev, old),
            "orders": change(len(current), len(prior)),
        },
    }
