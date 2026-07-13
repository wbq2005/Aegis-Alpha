from __future__ import annotations

from datetime import datetime
from decimal import ROUND_DOWN, Decimal
from typing import Protocol
from uuid import uuid4

from packages.portfolio_core.account import PaperAccount
from packages.portfolio_core.models import (
    AllocationConstraints,
    FeeSchedule,
    FillResult,
    OrderSide,
    OrderStatus,
    PaperOrder,
)
from packages.quant_core.models import Horizon, ResolvedDecision


class PortfolioAllocator(Protocol):
    def allocate(
        self,
        decision: ResolvedDecision,
        account: PaperAccount,
        price: Decimal,
        next_open_time: datetime,
    ) -> PaperOrder | None: ...


class BrokerSimulator(Protocol):
    def submit(self, order: PaperOrder) -> None: ...

    def fill_at_next_open(
        self, order: PaperOrder, open_price: Decimal, execution_time: datetime
    ) -> FillResult: ...


class GreedyPortfolioAllocator:
    """Deterministic board-lot allocator with capital and concentration constraints."""

    def __init__(self, constraints: AllocationConstraints, fees: FeeSchedule | None = None) -> None:
        self._constraints = constraints
        self._fees = fees or FeeSchedule()

    def allocate(
        self,
        decision: ResolvedDecision,
        account: PaperAccount,
        price: Decimal,
        next_open_time: datetime,
    ) -> PaperOrder | None:
        if not decision.execution_allowed or decision.total_target_weight <= 0:
            return None
        existing = account.positions.get(decision.stock_code)
        if existing is None and len(account.positions) >= self._constraints.max_total_positions:
            return None
        desired_weight = min(
            decision.total_target_weight, self._constraints.max_single_position_ratio
        )
        if decision.short_target_weight > 0 and decision.long_target_weight == 0:
            desired_weight = min(desired_weight, self._constraints.short_term_max_position_ratio)
            horizon = Horizon.SHORT
        else:
            horizon = Horizon.LONG
        if existing is None and horizon is Horizon.SHORT:
            short_positions = sum(
                position.short_term_quantity > 0 for position in account.positions.values()
            )
            if short_positions >= self._constraints.short_term_max_positions:
                return None
        if existing is None and horizon is Horizon.LONG:
            long_positions = sum(
                position.long_term_quantity > 0 for position in account.positions.values()
            )
            if long_positions >= self._constraints.long_term_max_positions:
                return None
        equity = account.total_equity
        existing_value = existing.market_value if existing else Decimal("0")
        max_spend_by_weight = max(Decimal("0"), equity * desired_weight - existing_value)
        max_spend_by_cash = max(
            Decimal("0"), account.available_cash - equity * self._constraints.minimum_cash_ratio
        )
        budget = min(max_spend_by_weight, max_spend_by_cash)
        slippage = Decimal(self._fees.slippage_bps) / Decimal("10000")
        lot_notional = price * (Decimal("1") + slippage) * self._constraints.board_lot_size
        estimated_commission = max(
            self._fees.minimum_commission, lot_notional * self._fees.commission_rate
        )
        lot_cost = lot_notional + estimated_commission
        lots = (budget / lot_cost).to_integral_value(rounding=ROUND_DOWN)
        quantity = int(lots) * self._constraints.board_lot_size
        if quantity <= 0:
            return None
        return PaperOrder(
            order_id=f"ORD-{uuid4().hex[:10]}",
            strategy_version="phase-1-rules-v1",
            stock_code=decision.stock_code,
            signal_time=decision.as_of_time,
            earliest_execution_time=next_open_time,
            side=OrderSide.BUY,
            target_weight=desired_weight,
            target_amount=price * quantity,
            target_quantity=quantity,
            horizon=horizon,
            thesis_id=f"THESIS-{decision.stock_code}-{horizon.value}",
            evidence_ids=decision.evidence_ids,
        )


class NextOpenFillModel:
    """Daily-bar paper broker: orders may fill only at a later session's open."""

    def __init__(self, fees: FeeSchedule) -> None:
        self._fees = fees

    def submit(self, order: PaperOrder) -> None:
        if order.status is not OrderStatus.CREATED:
            raise ValueError("only CREATED orders can be submitted")
        order.status = OrderStatus.PENDING

    def fill_at_next_open(
        self, order: PaperOrder, open_price: Decimal, execution_time: datetime
    ) -> FillResult:
        if order.status is not OrderStatus.PENDING:
            raise ValueError("only PENDING orders can fill")
        if execution_time < order.earliest_execution_time:
            raise ValueError("cannot fill before earliest_execution_time")
        slippage = Decimal(self._fees.slippage_bps) / Decimal("10000")
        fill_price = open_price * (Decimal("1") + slippage)
        notional = fill_price * order.target_quantity
        commission = max(self._fees.minimum_commission, notional * self._fees.commission_rate)
        stamp_duty = (
            notional * self._fees.stamp_duty_rate if order.side is OrderSide.SELL else Decimal("0")
        )
        order.status = OrderStatus.FILLED
        return FillResult(
            order_id=order.order_id,
            stock_code=order.stock_code,
            execution_time=execution_time,
            quantity=order.target_quantity,
            price=fill_price.quantize(Decimal("0.0001")),
            fees=(commission + stamp_duty).quantize(Decimal("0.01")),
        )
