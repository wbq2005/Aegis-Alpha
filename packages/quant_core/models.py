from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Horizon(StrEnum):
    SHORT = "SHORT"
    LONG = "LONG"


class Action(StrEnum):
    AVOID = "AVOID"
    WATCH = "WATCH"
    PROBE = "PROBE"
    BUY = "BUY"
    HOLD = "HOLD"
    REDUCE = "REDUCE"
    EXIT = "EXIT"


class ConflictLevel(StrEnum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class StockCandidate(BaseModel):
    model_config = ConfigDict(frozen=True)

    stock_code: str
    stock_name: str
    as_of_time: AwareDatetime
    short_score: Decimal = Field(ge=0, le=100)
    long_score: Decimal = Field(ge=0, le=100)
    data_completeness: Decimal = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(min_length=1)


class HorizonDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    stock_code: str
    horizon: Horizon
    action: Action
    as_of_time: AwareDatetime
    confidence: Decimal = Field(ge=0, le=1)
    target_weight: Decimal = Field(ge=0, le=1)
    trigger_conditions: list[str] = Field(min_length=1)
    invalidation_conditions: list[str] = Field(min_length=1)
    risk_warnings: list[str] = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)


class ResolvedDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    stock_code: str
    as_of_time: AwareDatetime
    short_action: Action
    long_action: Action
    final_action: Action
    short_target_weight: Decimal = Field(ge=0, le=1)
    long_target_weight: Decimal = Field(ge=0, le=1)
    total_target_weight: Decimal = Field(ge=0, le=1)
    confidence: Decimal = Field(ge=0, le=1)
    conflict_level: ConflictLevel
    execution_allowed: bool
    blocking_reasons: list[str]
    trigger_conditions: list[str] = Field(min_length=1)
    invalidation_conditions: list[str] = Field(min_length=1)
    risk_warnings: list[str] = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)
