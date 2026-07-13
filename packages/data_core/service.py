from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from packages.data_core.database import current_schema_version
from packages.data_core.models import (
    DailyBar,
    DataQualityIssue,
    ProviderHealth,
    QualityStatus,
)
from packages.data_core.providers.akshare import AKShareProvider
from packages.data_core.providers.base import ProviderError, ProviderRuntime
from packages.data_core.providers.tushare import TushareProvider
from packages.data_core.quality import CrossSourceReconciler, DailyBarQualityChecker
from packages.data_core.repositories import (
    AnnouncementRepository,
    DailyBarRepository,
    DataCatalogRepository,
    DataQualityRepository,
    FetchAuditRepository,
    IndexConstituentRepository,
    StockMasterRepository,
    TradingCalendarRepository,
)
from packages.data_core.storage import (
    NormalizedParquetStore,
    PITSnapshotStore,
    ProviderCache,
    RawSnapshotStore,
)

DatasetName = Literal["calendar", "csi300", "daily-bars", "announcements", "all"]
ProviderName = Literal["akshare", "tushare", "auto"]


@dataclass(frozen=True)
class DataInfrastructureConfig:
    database_path: Path
    raw_path: Path
    normalized_path: Path
    pit_snapshot_path: Path
    cache_path: Path
    provider_priorities: tuple[str, ...]
    timeout_seconds: float
    retry_count: int
    backoff_seconds: float
    rate_limit_per_second: float
    cache_ttl_seconds: int
    conflict_absolute_tolerance: Decimal
    conflict_relative_tolerance: Decimal
    degraded_mode: bool


class DataUpdateResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset: str
    provider: str
    started_at: AwareDatetime
    completed_at: AwareDatetime
    as_of_time: AwareDatetime
    rows_written: int = Field(ge=0)
    quality_issues: int = Field(ge=0)
    quality_status: QualityStatus
    warnings: list[str] = Field(default_factory=list)


class DataService:
    def __init__(self, config: DataInfrastructureConfig) -> None:
        self.config = config
        self.calendar_repository = TradingCalendarRepository(config.database_path)
        self.constituent_repository = IndexConstituentRepository(config.database_path)
        self.announcement_repository = AnnouncementRepository(config.database_path)
        self.daily_bar_repository = DailyBarRepository(config.database_path)
        self.stock_repository = StockMasterRepository(config.database_path)
        self.quality_repository = DataQualityRepository(config.database_path)
        self.fetch_repository = FetchAuditRepository(config.database_path)
        self.catalog_repository = DataCatalogRepository(config.database_path)
        self.normalized_store = NormalizedParquetStore(config.normalized_path)
        self.pit_snapshot_store = PITSnapshotStore(config.pit_snapshot_path)

    def provider_health(self) -> list[ProviderHealth]:
        return [self._akshare().health(), self._tushare().health()]

    def update(
        self,
        *,
        dataset: DatasetName,
        provider: ProviderName,
        start_date: date | None,
        end_date: date | None,
        symbols: list[str],
        offline: bool,
        force_refresh: bool,
        as_of_time: datetime | None = None,
    ) -> list[DataUpdateResult]:
        now = as_of_time or datetime.now(UTC)
        end = end_date or now.date()
        start = start_date or (end - timedelta(days=45))
        if end < start:
            raise ValueError("end_date cannot precede start_date")
        datasets = (
            ["calendar", "csi300", "stocks", "daily-bars", "announcements"]
            if dataset == "all"
            else [dataset]
        )
        results: list[DataUpdateResult] = []
        for item in datasets:
            if item in {"daily-bars", "announcements"} and not symbols:
                results.append(
                    DataUpdateResult(
                        dataset=item,
                        provider=provider,
                        started_at=now,
                        completed_at=datetime.now(UTC),
                        as_of_time=now,
                        rows_written=0,
                        quality_issues=0,
                        quality_status=QualityStatus.WARNING,
                        warnings=[f"{item} skipped because --symbols was not supplied"],
                    )
                )
                continue
            results.extend(
                self._update_one(
                    dataset=item,
                    provider=provider,
                    start_date=start,
                    end_date=end,
                    symbols=symbols,
                    offline=offline,
                    force_refresh=force_refresh,
                    as_of_time=now,
                )
            )
        return results

    def _update_one(
        self,
        *,
        dataset: str,
        provider: ProviderName,
        start_date: date,
        end_date: date,
        symbols: list[str],
        offline: bool,
        force_refresh: bool,
        as_of_time: datetime,
    ) -> list[DataUpdateResult]:
        candidates = self._provider_candidates(provider, dataset, offline)
        failures: list[str] = []
        for name in candidates:
            started_at = datetime.now(UTC)
            try:
                if name == "akshare":
                    return self._update_akshare(
                        dataset,
                        start_date,
                        end_date,
                        symbols,
                        offline,
                        force_refresh,
                        as_of_time,
                        started_at,
                        failures,
                    )
                if name == "tushare" and dataset == "calendar":
                    envelope = self._tushare().trading_calendar(
                        start_date,
                        end_date,
                        as_of_time=as_of_time,
                        offline=offline,
                        force_refresh=force_refresh,
                    )
                    self.calendar_repository.insert_many(envelope.data)
                    return [
                        self._result(
                            dataset,
                            name,
                            started_at,
                            as_of_time,
                            len(envelope.data),
                            0,
                            envelope.quality_status,
                            failures + envelope.warnings,
                        )
                    ]
                failures.append(f"{name} does not support dataset {dataset}")
            except (ProviderError, RuntimeError) as error:
                failures.append(f"{name} failed: {type(error).__name__}: {error}")
                if provider != "auto":
                    raise
        raise ProviderError("; ".join(failures) or f"no provider supports {dataset}")

    def _update_akshare(
        self,
        dataset: str,
        start_date: date,
        end_date: date,
        symbols: list[str],
        offline: bool,
        force_refresh: bool,
        as_of_time: datetime,
        started_at: datetime,
        inherited_warnings: list[str],
    ) -> list[DataUpdateResult]:
        provider = self._akshare()
        if dataset == "calendar":
            calendar_envelope = provider.trading_calendar(
                as_of_time=as_of_time,
                offline=offline,
                force_refresh=force_refresh,
            )
            filtered = [
                item
                for item in calendar_envelope.data
                if start_date <= item.trade_date <= end_date
            ]
            self.calendar_repository.insert_many(filtered)
            return [
                self._result(
                    dataset,
                    provider.name,
                    started_at,
                    as_of_time,
                    len(filtered),
                    0,
                    calendar_envelope.quality_status,
                    inherited_warnings + calendar_envelope.warnings,
                )
            ]
        if dataset == "csi300":
            constituent_envelope = provider.current_csi300(
                as_of_time=as_of_time,
                offline=offline,
                force_refresh=force_refresh,
            )
            self.constituent_repository.insert_many(constituent_envelope.data)
            return [
                self._result(
                    dataset,
                    provider.name,
                    started_at,
                    as_of_time,
                    len(constituent_envelope.data),
                    0,
                    constituent_envelope.quality_status,
                    inherited_warnings + constituent_envelope.warnings,
                )
            ]
        if dataset == "stocks":
            stock_envelope = provider.stock_list(
                as_of_time=as_of_time,
                offline=offline,
                force_refresh=force_refresh,
            )
            self.stock_repository.insert_many(stock_envelope.data)
            return [
                self._result(
                    dataset,
                    provider.name,
                    started_at,
                    as_of_time,
                    len(stock_envelope.data),
                    0,
                    stock_envelope.quality_status,
                    inherited_warnings + stock_envelope.warnings,
                )
            ]
        if dataset == "announcements":
            announcement_results: list[DataUpdateResult] = []
            for symbol in symbols:
                announcement_envelope = provider.announcements(
                    symbol,
                    start_date,
                    end_date,
                    as_of_time=as_of_time,
                    offline=offline,
                    force_refresh=force_refresh,
                )
                self.announcement_repository.insert_many(announcement_envelope.data)
                announcement_results.append(
                    self._result(
                        dataset,
                        provider.name,
                        started_at,
                        as_of_time,
                        len(announcement_envelope.data),
                        0,
                        announcement_envelope.quality_status,
                        inherited_warnings + announcement_envelope.warnings,
                    )
                )
            return announcement_results
        if dataset != "daily-bars":
            raise ProviderError(f"AKShare does not support dataset {dataset}")

        results: list[DataUpdateResult] = []
        for symbol in symbols:
            daily_envelope = provider.daily_bars(
                symbol,
                start_date,
                end_date,
                as_of_time=as_of_time,
                offline=offline,
                force_refresh=force_refresh,
            )
            issues = DailyBarQualityChecker().check(
                daily_envelope.data,
                run_id=f"update-{symbol}-{started_at.isoformat()}",
            )
            self.quality_repository.insert_many(issues)
            self.daily_bar_repository.insert_many(daily_envelope.data)
            self.normalized_store.write_models(
                dataset="daily-bars",
                provider=daily_envelope.provider,
                fetched_at=daily_envelope.fetched_at,
                records=list(daily_envelope.data),
            )
            conflict_issues = self._reconcile_symbol(symbol, as_of_time)
            results.append(
                self._result(
                    dataset,
                    provider.name,
                    started_at,
                    as_of_time,
                    len(daily_envelope.data),
                    len(issues) + len(conflict_issues),
                    (
                        QualityStatus.CONFLICT
                        if conflict_issues
                        else daily_envelope.quality_status
                    ),
                    inherited_warnings + daily_envelope.warnings,
                )
            )
        return results

    def _reconcile_symbol(
        self, symbol: str, detected_at: datetime
    ) -> list[DataQualityIssue]:
        bars = self.daily_bar_repository.all_latest()
        relevant = [bar for bar in bars if bar.stock_code == symbol]
        result = CrossSourceReconciler(
            absolute_tolerance=self.config.conflict_absolute_tolerance,
            relative_tolerance=self.config.conflict_relative_tolerance,
        ).reconcile_daily_bars(
            relevant,
            run_id=f"reconcile-{symbol}-{detected_at.isoformat()}",
            detected_at=detected_at,
        )
        if result.issues:
            conflict_records = [
                bar.model_copy(update={"known_at": detected_at, "fetched_time": detected_at})
                for bar in result.records
                if bar.quality_status is QualityStatus.CONFLICT
            ]
            self.daily_bar_repository.insert_many(conflict_records)
            self.quality_repository.insert_many(result.issues)
        return result.issues

    def doctor(self) -> dict[str, Any]:
        coverage = self.catalog_repository.coverage()
        issue_counts = self.quality_repository.counts()
        latest_fetches = [item.model_dump(mode="json") for item in self.fetch_repository.latest()]
        return {
            "schema_version": current_schema_version(self.config.database_path),
            "providers": [item.model_dump(mode="json") for item in self.provider_health()],
            "latest_fetches": latest_fetches,
            "quality_issue_counts": issue_counts,
            "conflict_count": issue_counts.get("CROSS_SOURCE_CONFLICT", 0),
            "coverage": coverage,
            "pit_query_healthy": self._pit_health_check(),
            "degraded_mode": self.config.degraded_mode,
        }

    def pit_query_daily_bars(self, symbol: str, as_of_time: datetime) -> list[DailyBar]:
        records = self.daily_bar_repository.as_of(symbol, as_of_time)
        if any(item.known_at > as_of_time for item in records):
            raise RuntimeError("PIT invariant violated: repository returned future knowledge")
        self.pit_snapshot_store.write(
            dataset="daily-bars",
            as_of_time=as_of_time,
            query_key=symbol,
            records=list(records),
        )
        return records

    def _pit_health_check(self) -> bool:
        records = self.daily_bar_repository.all_latest()
        if not records:
            return True
        cutoff = max(item.known_at for item in records)
        symbols = {item.stock_code for item in records}
        return all(
            item.known_at <= cutoff
            for symbol in symbols
            for item in self.daily_bar_repository.as_of(symbol, cutoff)
        )

    def _provider_candidates(
        self, provider: ProviderName, dataset: str, offline: bool
    ) -> list[str]:
        if provider != "auto":
            return [provider]
        if offline:
            return list(self.config.provider_priorities)
        health = {item.provider: item.status.value for item in self.provider_health()}
        candidates = [
            name
            for name in self.config.provider_priorities
            if health.get(name) == "AVAILABLE"
            and (name != "tushare" or dataset == "calendar")
        ]
        return candidates or list(self.config.provider_priorities)

    def _runtime(self, provider: str) -> ProviderRuntime:
        return ProviderRuntime(
            provider=provider,
            database_path=self.config.database_path,
            raw_store=RawSnapshotStore(self.config.raw_path),
            cache=ProviderCache(self.config.cache_path),
            timeout_seconds=self.config.timeout_seconds,
            retry_count=self.config.retry_count,
            backoff_seconds=self.config.backoff_seconds,
            calls_per_second=self.config.rate_limit_per_second,
            cache_ttl_seconds=self.config.cache_ttl_seconds,
        )

    def _akshare(self) -> AKShareProvider:
        return AKShareProvider(self._runtime("akshare"))

    def _tushare(self) -> TushareProvider:
        return TushareProvider(self._runtime("tushare"))

    @staticmethod
    def _result(
        dataset: str,
        provider: str,
        started_at: datetime,
        as_of_time: datetime,
        rows_written: int,
        issue_count: int,
        quality_status: QualityStatus,
        warnings: list[str],
    ) -> DataUpdateResult:
        return DataUpdateResult(
            dataset=dataset,
            provider=provider,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            as_of_time=as_of_time,
            rows_written=rows_written,
            quality_issues=issue_count,
            quality_status=quality_status,
            warnings=warnings,
        )
