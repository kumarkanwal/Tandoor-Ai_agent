from decimal import Decimal
from types import SimpleNamespace

from app.services.billing import BillLine, calculate_bill

SETTINGS = SimpleNamespace(
    gst_rate=Decimal("0.15"),
    delivery_min_order_pkr=Decimal(500),
    delivery_fee_pkr=Decimal(100),
    free_delivery_threshold_pkr=Decimal(1000),
)


def test_gst_rounds_half_up_and_delivery_fee_is_not_taxed() -> None:
    bill = calculate_bill([BillLine(Decimal(510), 1)], "delivery", SETTINGS)
    assert bill.gst_amount == Decimal(77)
    assert bill.delivery_fee == Decimal(100)
    assert bill.total == Decimal(687)


def test_delivery_thresholds_and_non_delivery() -> None:
    small = calculate_bill([BillLine(Decimal(499), 1)], "delivery", SETTINGS)
    assert small.delivery_shortfall == Decimal(1)
    free = calculate_bill([BillLine(Decimal(1000), 1)], "delivery", SETTINGS)
    assert free.delivery_fee == free.free_delivery_shortfall == 0
    pickup = calculate_bill([BillLine(Decimal(100), 1)], "takeaway", SETTINGS)
    assert pickup.delivery_fee == pickup.delivery_shortfall == 0
