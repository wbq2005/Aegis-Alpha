from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from packages.portfolio_core.models import FillResult, PaperOrder, Position
from packages.quant_core.models import Horizon


class PaperAccount(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    initial_cash: Decimal = Field(gt=0)
    available_cash: Decimal = Field(ge=0)
    frozen_cash: Decimal = Field(ge=0, default=Decimal("0"))
    positions: dict[str, Position] = Field(default_factory=dict)
    pending_orders: list[PaperOrder] = Field(default_factory=list)
    completed_orders: list[PaperOrder] = Field(default_factory=list)

    @classmethod
    def open(cls, initial_cash: Decimal) -> PaperAccount:
        return cls(initial_cash=initial_cash, available_cash=initial_cash)

    @property
    def total_equity(self) -> Decimal:
        return (
            self.available_cash
            + self.frozen_cash
            + sum((position.market_value for position in self.positions.values()), Decimal("0"))
        )

    def apply_buy_fill(self, order: PaperOrder, fill: FillResult) -> None:
        total_cost = fill.price * fill.quantity + fill.fees
        if total_cost > self.available_cash:
            raise ValueError("insufficient cash for fill")
        self.available_cash -= total_cost
        previous = self.positions.get(order.stock_code)
        old_quantity = previous.total_quantity if previous else 0
        old_cost = previous.average_cost * old_quantity if previous else Decimal("0")
        new_quantity = old_quantity + fill.quantity
        short_quantity = previous.short_term_quantity if previous else 0
        long_quantity = previous.long_term_quantity if previous else 0
        if order.horizon is Horizon.SHORT:
            short_quantity += fill.quantity
        else:
            long_quantity += fill.quantity
        opened_at: datetime = previous.opened_at if previous else fill.execution_time
        self.positions[order.stock_code] = Position(
            stock_code=order.stock_code,
            total_quantity=new_quantity,
            available_quantity=new_quantity,
            average_cost=(old_cost + total_cost) / new_quantity,
            market_value=fill.price * new_quantity,
            unrealized_pnl=Decimal("0"),
            realized_pnl=previous.realized_pnl if previous else Decimal("0"),
            short_term_quantity=short_quantity,
            long_term_quantity=long_quantity,
            opened_at=opened_at,
            last_updated_at=fill.execution_time,
        )
