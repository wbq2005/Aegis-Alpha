from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Generic, TypeVar

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Market(StrEnum):
    A_SHARE = "A_SHARE"
    SSE = "SSE"
    SZSE = "SZSE"
    BSE = "BSE"


class QualityStatus(StrEnum):
    GOOD = "GOOD"
    WARNING = "WARNING"
    INCOMPLETE = "INCOMPLETE"
    CONFLICT = "CONFLICT"
    INVALID = "INVALID"


class AdjustmentType(StrEnum):
    NONE = "NONE"
    FORWARD = "FORWARD"
    BACKWARD = "BACKWARD"


class FactorType(StrEnum):
    FORWARD = "FORWARD"
    BACKWARD = "BACKWARD"


class StatementType(StrEnum):
    BALANCE_SHEET = "BALANCE_SHEET"
    INCOME_STATEMENT = "INCOME_STATEMENT"
    CASH_FLOW = "CASH_FLOW"
    FINANCIAL_INDICATOR = "FINANCIAL_INDICATOR"


class AnnouncementStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REVISED = "REVISED"
    WITHDRAWN = "WITHDRAWN"


class CorporateActionType(StrEnum):
    CASH_DIVIDEND = "CASH_DIVIDEND"
    STOCK_DIVIDEND = "STOCK_DIVIDEND"
    RIGHTS_ISSUE = "RIGHTS_ISSUE"
    SPLIT = "SPLIT"
    MERGER = "MERGER"
    OTHER = "OTHER"


class IssueSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class FetchStatus(StrEnum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    UNAVAILABLE = "UNAVAILABLE"
    CACHE_HIT = "CACHE_HIT"


class ProviderHealthStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"


class Evidence(FrozenModel):
    """A fact with explicit availability time and provenance."""

    evidence_id: str
    stock_code: str
    source_type: str
    source_name: str
    source_url: str | None = None
    event_time: AwareDatetime
    published_time: AwareDatetime
    fetched_time: AwareDatetime
    known_at: AwareDatetime
    raw_value: str | Decimal | None = None
    normalized_value: str | Decimal | None = None
    reliability_level: int = Field(ge=1, le=5)
    content_hash: str

    @model_validator(mode="after")
    def validate_timeline(self) -> Evidence:
        if self.known_at < self.published_time:
            raise ValueError("known_at cannot precede published_time")
        if self.fetched_time < self.published_time:
            raise ValueError("fetched_time cannot precede published_time")
        return self


class MarketSnapshot(FrozenModel):
    """Market features that were knowable at a particular cutoff."""

    stock_code: str
    stock_name: str
    as_of_time: AwareDatetime
    close: Decimal = Field(gt=0)
    next_trading_day: datetime
    next_open: Decimal = Field(gt=0)
    features: dict[str, Decimal]
    evidence_ids: list[str] = Field(min_length=1)


class FixtureBundle(BaseModel):
    evidence: list[Evidence]
    snapshots: list[MarketSnapshot]
    metadata: dict[str, Any] = Field(default_factory=dict)


class TradingCalendarEntry(FrozenModel):
    trade_date: date
    market: Market
    is_open: bool
    previous_trade_date: date | None = None
    next_trade_date: date | None = None
    source: str
    fetched_time: AwareDatetime
    known_at: AwareDatetime


class IndexConstituentVersion(FrozenModel):
    index_code: str
    stock_code: str
    effective_from: date
    effective_to: date | None = None
    announced_at: AwareDatetime | None = None
    known_at: AwareDatetime
    source: str
    source_record_id: str
    content_hash: str

    @model_validator(mode="after")
    def validate_effective_range(self) -> IndexConstituentVersion:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        if self.announced_at is not None and self.known_at < self.announced_at:
            raise ValueError("known_at cannot precede announced_at")
        return self


class DailyBar(FrozenModel):
    stock_code: str
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    amount: Decimal
    pre_close: Decimal | None = None
    pct_change: Decimal | None = None
    adjustment_type: AdjustmentType = AdjustmentType.NONE
    source: str
    fetched_time: AwareDatetime
    known_at: AwareDatetime
    quality_status: QualityStatus = QualityStatus.GOOD


class AdjustmentFactor(FrozenModel):
    stock_code: str
    trade_date: date
    factor: Decimal
    factor_type: FactorType
    source: str
    fetched_time: AwareDatetime
    known_at: AwareDatetime


class FinancialStatementRecord(FrozenModel):
    stock_code: str
    report_period: date
    statement_type: StatementType
    announcement_date: date
    actual_announcement_time: AwareDatetime | None = None
    known_at: AwareDatetime
    metric_name: str
    metric_value: Decimal | None
    unit: str
    currency: str
    revision_no: int = Field(ge=0)
    source: str
    content_hash: str

    @model_validator(mode="after")
    def validate_known_time(self) -> FinancialStatementRecord:
        if self.actual_announcement_time and self.known_at < self.actual_announcement_time:
            raise ValueError("known_at cannot precede actual_announcement_time")
        return self


class AnnouncementMetadata(FrozenModel):
    announcement_id: str
    stock_code: str
    title: str
    category: str
    published_time: AwareDatetime
    known_at: AwareDatetime
    official_url: str
    source: str
    content_hash: str
    revision_of: str | None = None
    status: AnnouncementStatus = AnnouncementStatus.ACTIVE

    @model_validator(mode="after")
    def validate_known_time(self) -> AnnouncementMetadata:
        if self.known_at < self.published_time:
            raise ValueError("known_at cannot precede published_time")
        return self


class CorporateAction(FrozenModel):
    stock_code: str
    action_type: CorporateActionType
    announcement_date: date
    ex_date: date | None = None
    record_date: date | None = None
    payable_date: date | None = None
    parameters: dict[str, str | int | Decimal | None]
    known_at: AwareDatetime
    source: str
    content_hash: str


class DataQualityIssue(FrozenModel):
    issue_id: str
    dataset: str
    entity_key: str
    issue_type: str
    severity: IssueSeverity
    detected_at: AwareDatetime
    details: dict[str, Any]
    source: str
    run_id: str


class SourceFetchRecord(FrozenModel):
    provider: str
    endpoint: str
    request_fingerprint: str
    started_at: AwareDatetime
    completed_at: AwareDatetime
    status: FetchStatus
    row_count: int = Field(ge=0)
    error_type: str | None = None
    error_message: str | None = None
    retry_count: int = Field(ge=0)
    schema_version: str


class StockMaster(FrozenModel):
    stock_code: str
    stock_name: str
    market: Market
    source: str
    fetched_time: AwareDatetime
    known_at: AwareDatetime
    quality_status: QualityStatus = QualityStatus.GOOD


T = TypeVar("T")


class ProviderEnvelope(FrozenModel, Generic[T]):
    data: list[T]
    provider: str
    fetched_at: AwareDatetime
    as_of_time: AwareDatetime
    schema_version: str
    warnings: list[str] = Field(default_factory=list)
    quality_status: QualityStatus = QualityStatus.GOOD


class ProviderHealth(FrozenModel):
    provider: str
    status: ProviderHealthStatus
    checked_at: AwareDatetime
    detail: str
    capabilities: list[str] = Field(default_factory=list)
