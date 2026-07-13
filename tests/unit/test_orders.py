from datetime import datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from packages.portfolio_core.models import (
    FeeSchedule,
    OrderSide,
    OrderStatus,
    PaperOrder,
)
from packages.portfolio_core.services import NextOpenFillModel
from packages.quant_core.models import Horizon

SIGNAL = datetime.fromisoformat("2026-07-10T15:30:00+08:00")
NEXT_OPEN = datetime.fromisoformat("2026-07-13T09:30:00+08:00")


def make_order(execution_time: datetime = NEXT_OPEN) -> PaperOrder:
    return PaperOrder(
        order_id="ORD-TEST",
        strategy_version="test",
        stock_code="600000.SH",
        signal_time=SIGNAL,
        earliest_execution_time=execution_time,
        side=OrderSide.BUY,
        target_weight=Decimal("0.10"),
        target_amount=Decimal("4000"),
        target_quantity=200,
        horizon=Horizon.SHORT,
        thesis_id="THESIS-TEST",
        evidence_ids=["EVD-1"],
    )


def test_same_session_execution_is_rejected() -> None:
    with pytest.raises(ValidationError, match="after signal_time"):
        make_order(SIGNAL)


def test_order_status_flows_created_pending_filled() -> None:
    order = make_order()
    broker = NextOpenFillModel(FeeSchedule())

    assert order.status is OrderStatus.CREATED
    broker.submit(order)
    assert order.status is OrderStatus.PENDING
    fill = broker.fill_at_next_open(order, Decimal("20.10"), NEXT_OPEN)

    assert order.status is OrderStatus.FILLED
    assert fill.execution_time > order.signal_time
