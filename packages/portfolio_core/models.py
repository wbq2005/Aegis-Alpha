from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from packages.quant_core.models import Horizon


class OrderSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    MARKET_SIM = "MARKET_SIM"
    LIMIT_SIM = "LIMIT_SIM"
    TRIGGER_SIM = "TRIGGER_SIM"


class OrderStatus(StrEnum):
    CREATED = "CREATED"
    PENDING = "PENDING"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class PaperOrder(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    order_id: str
    strategy_version: str
    stock_code: str
    signal_time: AwareDatetime
    earliest_execution_time: AwareDatetime
    side: OrderSide
    order_type: OrderType = OrderType.MARKET_SIM
    target_weight: Decimal = Field(gt=0, le=1)
    target_amount: Decimal = Field(gt=0)
    target_quantity: int = Field(gt=0)
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    expires_at: datetime | None = None
    horizon: Horizon
    thesis_id: str
    evidence_ids: list[str] = Field(min_length=1)
    status: OrderStatus = OrderStatus.CREATED

    @model_validator(mode="after")
    def validate_execution(self) -> PaperOrder:
        if self.earliest_execution_time <= self.signal_time:
            raise ValueError("paper orders must execute after signal_time")
        if self.target_quantity % 100 != 0:
            raise ValueError("A-share target_quantity must be a 100-share board lot")
        return self


class Position(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    stock_code: str
    total_quantity: int = Field(ge=0)
    available_quantity: int = Field(ge=0)
    average_cost: Decimal = Field(ge=0)
    market_value: Decimal = Field(ge=0)
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    short_term_quantity: int = Field(ge=0)
    long_term_quantity: int = Field(ge=0)
    opened_at: AwareDatetime
    last_updated_at: AwareDatetime


class FillResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    order_id: str
    stock_code: str
    execution_time: AwareDatetime
    quantity: int = Field(gt=0)
    price: Decimal = Field(gt=0)
    fees: Decimal = Field(ge=0)


class AllocationConstraints(BaseModel):
    model_config = ConfigDict(frozen=True)

    initial_capital: Decimal = Decimal("50000.00")
    max_total_positions: int = 6
    long_term_max_positions: int = 5
    short_term_max_positions: int = 3
    max_single_position_ratio: Decimal = Decimal("0.20")
    short_term_max_position_ratio: Decimal = Decimal("0.10")
    minimum_cash_ratio: Decimal = Decimal("0.20")
    board_lot_size: int = 100


class FeeSchedule(BaseModel):
    model_config = ConfigDict(frozen=True)

    commission_rate: Decimal = Decimal("0.0003")
    minimum_commission: Decimal = Decimal("5.00")
    stamp_duty_rate: Decimal = Decimal("0.0005")
    slippage_bps: int = 5
