from datetime import UTC, date, datetime
from decimal import Decimal

from packages.data_core.models import (
    AdjustmentType,
    DailyBar,
    Market,
    QualityStatus,
    TradingCalendarEntry,
)
from packages.data_core.quality import (
    CrossSourceReconciler,
    DailyBarQualityChecker,
    strategy_eligible_bars,
)

NOW = datetime(2025, 7, 1, 8, tzinfo=UTC)


def bar(
    *,
    source: str = "akshare",
    open_price: str = "10.00",
    high: str = "10.20",
    low: str = "9.90",
    close: str = "10.10",
    trade_date: date = date(2025, 6, 30),
) -> DailyBar:
    return DailyBar(
        stock_code="600000.SH",
        trade_date=trade_date,
        open=Decimal(open_price),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=Decimal("100000"),
        amount=Decimal("1000000"),
        pre_close=Decimal("10.00"),
        pct_change=Decimal("0.01"),
        adjustment_type=AdjustmentType.NONE,
        source=source,
        fetched_time=NOW,
        known_at=NOW,
    )


def test_duplicate_daily_bar_is_detected() -> None:
    record = bar()

    issues = DailyBarQualityChecker().check([record, record], run_id="duplicate")

    assert "DUPLICATE_PRIMARY_KEY" in {item.issue_type for item in issues}


def test_invalid_ohlc_relationships_are_detected() -> None:
    invalid = bar(open_price="11", high="9", low="10", close="8")

    issues = DailyBarQualityChecker().check([invalid], run_id="ohlc")

    issue_types = {item.issue_type for item in issues}
    assert {"HIGH_BELOW_LOW", "OPEN_OUTSIDE_RANGE", "CLOSE_OUTSIDE_RANGE"} <= issue_types


def test_cross_source_conflict_preserves_both_values_and_never_averages() -> None:
    left = bar(source="akshare", close="10.10")
    right = bar(source="tushare", close="10.50")
    reconciler = CrossSourceReconciler(
        absolute_tolerance=Decimal("0.01"), relative_tolerance=Decimal("0.001")
    )

    result = reconciler.reconcile_daily_bars([left, right], run_id="conflict")

    assert {item.close for item in result.records} == {Decimal("10.10"), Decimal("10.50")}
    assert all(item.quality_status is QualityStatus.CONFLICT for item in result.records)
    assert result.issues[0].details["policy"] == "preserve-both-no-average"


def test_conflict_is_blocked_from_strategy_unless_degraded_mode_is_explicit() -> None:
    conflict = bar().model_copy(update={"quality_status": QualityStatus.CONFLICT})

    assert strategy_eligible_bars([conflict]) == []
    assert strategy_eligible_bars([conflict], degraded_mode=True) == [conflict]


def test_bar_on_non_trading_day_generates_structured_warning() -> None:
    weekend = date(2025, 6, 29)
    calendar = [
        TradingCalendarEntry(
            trade_date=weekend,
            market=Market.A_SHARE,
            is_open=False,
            previous_trade_date=date(2025, 6, 27),
            next_trade_date=date(2025, 6, 30),
            source="fixture",
            fetched_time=NOW,
            known_at=NOW,
        )
    ]

    issues = DailyBarQualityChecker().check(
        [bar(trade_date=weekend)], run_id="calendar", calendar=calendar
    )

    assert "BAR_ON_NON_TRADING_DAY" in {item.issue_type for item in issues}
