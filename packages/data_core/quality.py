from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Any

from packages.data_core.models import (
    AdjustmentFactor,
    DailyBar,
    DataQualityIssue,
    FinancialStatementRecord,
    IndexConstituentVersion,
    IssueSeverity,
    QualityStatus,
    TradingCalendarEntry,
)
from packages.data_core.utils import content_hash


def _issue(
    *,
    dataset: str,
    entity_key: str,
    issue_type: str,
    severity: IssueSeverity,
    details: dict[str, Any],
    source: str,
    run_id: str,
    detected_at: datetime,
) -> DataQualityIssue:
    payload = {
        "dataset": dataset,
        "entity_key": entity_key,
        "issue_type": issue_type,
        "details": details,
        "source": source,
        "run_id": run_id,
    }
    return DataQualityIssue(
        issue_id=content_hash(payload),
        dataset=dataset,
        entity_key=entity_key,
        issue_type=issue_type,
        severity=severity,
        detected_at=detected_at,
        details=details,
        source=source,
        run_id=run_id,
    )


class DailyBarQualityChecker:
    def __init__(self, *, abnormal_return: Decimal = Decimal("0.25")) -> None:
        self.abnormal_return = abnormal_return

    def check(
        self,
        bars: Sequence[DailyBar],
        *,
        run_id: str,
        calendar: Sequence[TradingCalendarEntry] = (),
        detected_at: datetime | None = None,
    ) -> list[DataQualityIssue]:
        now = detected_at or datetime.now(UTC)
        issues: list[DataQualityIssue] = []
        seen: set[tuple[str, date, str, str, datetime]] = set()
        open_dates = {item.trade_date for item in calendar if item.is_open}
        calendar_dates = {item.trade_date for item in calendar}

        for bar in bars:
            key = (
                bar.stock_code,
                bar.trade_date,
                bar.adjustment_type.value,
                bar.source,
                bar.known_at,
            )
            entity_key = f"{bar.stock_code}:{bar.trade_date}:{bar.source}"
            if key in seen:
                issues.append(
                    _issue(
                        dataset="daily-bars",
                        entity_key=entity_key,
                        issue_type="DUPLICATE_PRIMARY_KEY",
                        severity=IssueSeverity.ERROR,
                        details={"key": [str(item) for item in key]},
                        source=bar.source,
                        run_id=run_id,
                        detected_at=now,
                    )
                )
            seen.add(key)

            if bar.high < bar.low:
                issues.append(self._bar_issue(bar, "HIGH_BELOW_LOW", run_id, now))
            if not bar.low <= bar.open <= bar.high:
                issues.append(self._bar_issue(bar, "OPEN_OUTSIDE_RANGE", run_id, now))
            if not bar.low <= bar.close <= bar.high:
                issues.append(self._bar_issue(bar, "CLOSE_OUTSIDE_RANGE", run_id, now))
            if bar.volume < 0:
                issues.append(self._bar_issue(bar, "NEGATIVE_VOLUME", run_id, now))
            if bar.amount < 0:
                issues.append(self._bar_issue(bar, "NEGATIVE_AMOUNT", run_id, now))
            if bar.known_at > bar.fetched_time:
                issues.append(self._bar_issue(bar, "KNOWN_AFTER_FETCH", run_id, now))
            if calendar_dates and bar.trade_date not in open_dates:
                issues.append(self._bar_issue(bar, "BAR_ON_NON_TRADING_DAY", run_id, now))
            if bar.pct_change is not None and abs(bar.pct_change) > self.abnormal_return:
                issues.append(
                    self._bar_issue(
                        bar,
                        "ABNORMAL_PCT_CHANGE",
                        run_id,
                        now,
                        severity=IssueSeverity.WARNING,
                        details={"pct_change": str(bar.pct_change)},
                    )
                )

        if open_dates:
            by_symbol: dict[str, set[date]] = defaultdict(set)
            for bar in bars:
                by_symbol[bar.stock_code].add(bar.trade_date)
            if bars:
                minimum = min(bar.trade_date for bar in bars)
                maximum = max(bar.trade_date for bar in bars)
                expected = {item for item in open_dates if minimum <= item <= maximum}
                for symbol, actual in by_symbol.items():
                    for missing_date in sorted(expected - actual):
                        issues.append(
                            _issue(
                                dataset="daily-bars",
                                entity_key=f"{symbol}:{missing_date}",
                                issue_type="MISSING_TRADING_DAY_BAR",
                                severity=IssueSeverity.WARNING,
                                details={"trade_date": missing_date.isoformat()},
                                source="cross-dataset",
                                run_id=run_id,
                                detected_at=now,
                            )
                        )
        return issues

    @staticmethod
    def _bar_issue(
        bar: DailyBar,
        issue_type: str,
        run_id: str,
        detected_at: datetime,
        *,
        severity: IssueSeverity = IssueSeverity.ERROR,
        details: dict[str, Any] | None = None,
    ) -> DataQualityIssue:
        return _issue(
            dataset="daily-bars",
            entity_key=f"{bar.stock_code}:{bar.trade_date}:{bar.source}",
            issue_type=issue_type,
            severity=severity,
            details=details or {},
            source=bar.source,
            run_id=run_id,
            detected_at=detected_at,
        )


class AdjustmentQualityChecker:
    def check(
        self,
        factors: Sequence[AdjustmentFactor],
        *,
        run_id: str,
        detected_at: datetime | None = None,
    ) -> list[DataQualityIssue]:
        now = detected_at or datetime.now(UTC)
        issues: list[DataQualityIssue] = []
        for factor in factors:
            if factor.factor <= 0:
                issues.append(
                    _issue(
                        dataset="adjustment-factors",
                        entity_key=f"{factor.stock_code}:{factor.trade_date}",
                        issue_type="NON_POSITIVE_ADJUSTMENT_FACTOR",
                        severity=IssueSeverity.ERROR,
                        details={"factor": str(factor.factor)},
                        source=factor.source,
                        run_id=run_id,
                        detected_at=now,
                    )
                )
        return issues

    def check_adjusted_price_jumps(
        self,
        bars: Sequence[DailyBar],
        *,
        run_id: str,
        jump_threshold: Decimal = Decimal("0.50"),
        detected_at: datetime | None = None,
    ) -> list[DataQualityIssue]:
        now = detected_at or datetime.now(UTC)
        issues: list[DataQualityIssue] = []
        grouped: dict[tuple[str, str, str], list[DailyBar]] = defaultdict(list)
        for bar in bars:
            grouped[(bar.stock_code, bar.adjustment_type.value, bar.source)].append(bar)
        for group in grouped.values():
            ordered = sorted(group, key=lambda item: item.trade_date)
            for previous, current in pairwise(ordered):
                if previous.close == 0:
                    continue
                change = abs(current.close / previous.close - Decimal(1))
                if change > jump_threshold:
                    issues.append(
                        _issue(
                            dataset="daily-bars",
                            entity_key=f"{current.stock_code}:{current.trade_date}",
                            issue_type="ADJUSTED_PRICE_JUMP",
                            severity=IssueSeverity.WARNING,
                            details={"relative_jump": str(change)},
                            source=current.source,
                            run_id=run_id,
                            detected_at=now,
                        )
                    )
        return issues


class IndexConstituentQualityChecker:
    def check(
        self,
        records: Sequence[IndexConstituentVersion],
        *,
        run_id: str,
        detected_at: datetime | None = None,
    ) -> list[DataQualityIssue]:
        now = detected_at or datetime.now(UTC)
        issues: list[DataQualityIssue] = []
        grouped: dict[tuple[str, str, str], list[IndexConstituentVersion]] = defaultdict(list)
        for record in records:
            grouped[(record.index_code, record.stock_code, record.source)].append(record)
        for key, versions in grouped.items():
            ordered = sorted(versions, key=lambda item: item.effective_from)
            for previous, current in pairwise(ordered):
                if previous.effective_to is None or previous.effective_to >= current.effective_from:
                    issues.append(
                        _issue(
                            dataset="csi300",
                            entity_key=":".join(key),
                            issue_type="OVERLAPPING_EFFECTIVE_INTERVAL",
                            severity=IssueSeverity.ERROR,
                            details={
                                "previous_from": previous.effective_from.isoformat(),
                                "previous_to": (
                                    previous.effective_to.isoformat()
                                    if previous.effective_to
                                    else None
                                ),
                                "current_from": current.effective_from.isoformat(),
                            },
                            source=current.source,
                            run_id=run_id,
                            detected_at=now,
                        )
                    )
        return issues


class FinancialQualityChecker:
    def check(
        self,
        records: Sequence[FinancialStatementRecord],
        *,
        run_id: str,
        detected_at: datetime | None = None,
    ) -> list[DataQualityIssue]:
        now = detected_at or datetime.now(UTC)
        issues: list[DataQualityIssue] = []
        grouped: dict[tuple[str, date, str, str, str], list[FinancialStatementRecord]] = (
            defaultdict(list)
        )
        for record in records:
            grouped[
                (
                    record.stock_code,
                    record.report_period,
                    record.statement_type.value,
                    record.metric_name,
                    record.source,
                )
            ].append(record)
        for key, versions in grouped.items():
            ordered = sorted(versions, key=lambda item: item.known_at)
            for previous, current in pairwise(ordered):
                if current.revision_no < previous.revision_no:
                    issues.append(
                        _issue(
                            dataset="financials",
                            entity_key=":".join(str(item) for item in key),
                            issue_type="REVISION_NUMBER_REGRESSION",
                            severity=IssueSeverity.ERROR,
                            details={
                                "previous": previous.revision_no,
                                "current": current.revision_no,
                            },
                            source=current.source,
                            run_id=run_id,
                            detected_at=now,
                        )
                    )
        return issues


class TimelineQualityChecker:
    def check(
        self,
        rows: Iterable[Mapping[str, object]],
        *,
        dataset: str,
        run_id: str,
        source: str,
        detected_at: datetime | None = None,
    ) -> list[DataQualityIssue]:
        now = detected_at or datetime.now(UTC)
        issues: list[DataQualityIssue] = []
        for index, row in enumerate(rows):
            known_at = row.get("known_at")
            published = row.get("published_time")
            if (
                isinstance(known_at, datetime)
                and isinstance(published, datetime)
                and known_at < published
            ):
                issues.append(
                        _issue(
                            dataset=dataset,
                            entity_key=str(row.get("id", index)),
                            issue_type="KNOWN_BEFORE_PUBLISHED",
                            severity=IssueSeverity.ERROR,
                            details={
                                "known_at": known_at.isoformat(),
                                "published_time": published.isoformat(),
                            },
                            source=source,
                            run_id=run_id,
                            detected_at=now,
                        )
                )
        return issues


@dataclass(frozen=True)
class ReconciliationResult:
    records: list[DailyBar]
    issues: list[DataQualityIssue]


class CrossSourceReconciler:
    FIELDS = ("open", "high", "low", "close", "volume", "amount")

    def __init__(
        self,
        *,
        absolute_tolerance: Decimal,
        relative_tolerance: Decimal,
    ) -> None:
        self.absolute_tolerance = absolute_tolerance
        self.relative_tolerance = relative_tolerance

    def reconcile_daily_bars(
        self,
        bars: Sequence[DailyBar],
        *,
        run_id: str,
        detected_at: datetime | None = None,
    ) -> ReconciliationResult:
        now = detected_at or datetime.now(UTC)
        grouped: dict[tuple[str, date, str], list[DailyBar]] = defaultdict(list)
        for bar in bars:
            grouped[(bar.stock_code, bar.trade_date, bar.adjustment_type.value)].append(bar)
        conflicting_ids: set[int] = set()
        issues: list[DataQualityIssue] = []
        for key, group in grouped.items():
            if len({item.source for item in group}) < 2:
                continue
            reference = group[0]
            for candidate in group[1:]:
                differences: dict[str, dict[str, str]] = {}
                for field in self.FIELDS:
                    left = getattr(reference, field)
                    right = getattr(candidate, field)
                    if self._different(left, right):
                        differences[field] = {
                            reference.source: str(left),
                            candidate.source: str(right),
                        }
                if differences:
                    conflicting_ids.update({id(reference), id(candidate)})
                    issues.append(
                        _issue(
                            dataset="daily-bars",
                            entity_key=":".join(str(item) for item in key),
                            issue_type="CROSS_SOURCE_CONFLICT",
                            severity=IssueSeverity.ERROR,
                            details={
                                "sources": [reference.source, candidate.source],
                                "differences": differences,
                                "policy": "preserve-both-no-average",
                            },
                            source="cross-source-reconciler",
                            run_id=run_id,
                            detected_at=now,
                        )
                    )
        reconciled = [
            bar.model_copy(update={"quality_status": QualityStatus.CONFLICT})
            if id(bar) in conflicting_ids
            else bar
            for bar in bars
        ]
        return ReconciliationResult(records=reconciled, issues=issues)

    def _different(self, left: Decimal, right: Decimal) -> bool:
        difference = abs(left - right)
        scale = max(abs(left), abs(right))
        relative = difference / scale if scale != 0 else Decimal(0)
        return difference > self.absolute_tolerance and relative > self.relative_tolerance


def strategy_eligible_bars(
    bars: Iterable[DailyBar], *, degraded_mode: bool = False
) -> list[DailyBar]:
    if degraded_mode:
        return [bar for bar in bars if bar.quality_status is not QualityStatus.INVALID]
    blocked = {QualityStatus.CONFLICT, QualityStatus.INVALID}
    return [bar for bar in bars if bar.quality_status not in blocked]
