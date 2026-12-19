"""Pure billing rules, with monetary arithmetic in Decimal."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol


class BillSettings(Protocol):
    gst_rate: Decimal
    delivery_min_order_pkr: Decimal
    delivery_fee_pkr: Decimal
    free_delivery_threshold_pkr: Decimal


@dataclass(frozen=True)
class BillLine:
    unit_price: Decimal
    quantity: int


@dataclass(frozen=True)
class Bill:
    subtotal: Decimal
    gst_rate: Decimal
    gst_amount: Decimal
    delivery_fee: Decimal
    total: Decimal
    delivery_shortfall: Decimal
    free_delivery_shortfall: Decimal


def calculate_bill(
    lines: Iterable[BillLine], order_type: str | None, settings: BillSettings
) -> Bill:
    from app.services.business_settings import effective

    settings = effective(settings)
    subtotal = sum((line.unit_price * line.quantity for line in lines), Decimal(0))
    gst = (subtotal * settings.gst_rate).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    delivery = order_type == "delivery"
    fee = (
        settings.delivery_fee_pkr
        if delivery and subtotal < settings.free_delivery_threshold_pkr
        else Decimal(0)
    )
    return Bill(
        subtotal=subtotal,
        gst_rate=settings.gst_rate,
        gst_amount=gst,
        delivery_fee=fee,
        total=subtotal + gst + fee,
        delivery_shortfall=max(settings.delivery_min_order_pkr - subtotal, Decimal(0))
        if delivery
        else Decimal(0),
        free_delivery_shortfall=max(
            settings.free_delivery_threshold_pkr - subtotal, Decimal(0)
        )
        if delivery
        else Decimal(0),
    )
