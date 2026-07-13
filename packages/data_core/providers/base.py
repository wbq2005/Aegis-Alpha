from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Protocol, TypeVar

from packages.data_core.models import (
    DataQualityIssue,
    FetchStatus,
    IssueSeverity,
    SourceFetchRecord,
)
from packages.data_core.repositories import (
    DataQualityRepository,
    FetchAuditRepository,
    RawSnapshotRepository,
)
from packages.data_core.storage import ProviderCache, RawSnapshotStore
from packages.data_core.utils import content_hash, request_fingerprint


class TabularFrame(Protocol):
    @property
    def columns(self) -> Sequence[object]: ...

    def to_dict(self, orient: str) -> list[dict[str, object]]: ...


class ProviderError(RuntimeError):
    pass


class ProviderUnavailableError(ProviderError):
    pass


class ProviderPermissionError(ProviderError):
    pass


class ProviderSchemaError(ProviderError):
    pass


class ProviderTimeoutError(ProviderError):
    pass


class OfflineCacheMissError(ProviderError):
    pass


class RateLimiter:
    def __init__(self, calls_per_second: float) -> None:
        if calls_per_second <= 0:
            raise ValueError("calls_per_second must be positive")
        self._minimum_interval = 1.0 / calls_per_second
        self._lock = threading.Lock()
        self._last_call = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            remaining = self._minimum_interval - (now - self._last_call)
            if remaining > 0:
                time.sleep(remaining)
            self._last_call = time.monotonic()


def normalize_tabular_value(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, (str, int, bool, Decimal, date, datetime)):
        return value.isoformat() if isinstance(value, (date, datetime)) else value
    if isinstance(value, Enum):
        return value.value
    item_method = getattr(value, "item", None)
    if callable(item_method):
        normalized = item_method()
        return normalize_tabular_value(normalized)
    return str(value)


def frame_records(frame: TabularFrame) -> tuple[list[str], list[dict[str, object]]]:
    columns = [str(column) for column in frame.columns]
    records = frame.to_dict(orient="records")
    normalized = [
        {str(key): normalize_tabular_value(value) for key, value in record.items()}
        for record in records
    ]
    return columns, normalized


def sanitize_error(error: BaseException, secrets: Sequence[str] = ()) -> str:
    message = str(error)
    for secret in secrets:
        if secret:
            message = message.replace(secret, "***REDACTED***")
    return message[:1000]


def classify_error(error: BaseException) -> type[ProviderError]:
    if isinstance(error, ProviderError):
        return type(error)
    message = str(error).lower()
    permission_terms = ("permission", "权限", "积分", "forbidden", "unauthorized", "token")
    if any(term in message for term in permission_terms):
        return ProviderPermissionError
    if isinstance(error, (ModuleNotFoundError, ImportError)):
        return ProviderUnavailableError
    return ProviderError


T = TypeVar("T")


class ProviderRuntime:
    """Bounded network execution with immutable raw capture and audit records."""

    def __init__(
        self,
        *,
        provider: str,
        database_path: Path,
        raw_store: RawSnapshotStore,
        cache: ProviderCache,
        timeout_seconds: float,
        retry_count: int,
        backoff_seconds: float,
        calls_per_second: float,
        cache_ttl_seconds: int,
        now: Callable[[], datetime] | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if retry_count < 0:
            raise ValueError("retry_count cannot be negative")
        self.provider = provider
        self.database_path = database_path
        self.raw_store = raw_store
        self.cache = cache
        self.timeout_seconds = timeout_seconds
        self.retry_count = retry_count
        self.backoff_seconds = backoff_seconds
        self.cache_ttl_seconds = cache_ttl_seconds
        self._now = now or (lambda: datetime.now(UTC))
        self._sleeper = sleeper
        self._limiter = RateLimiter(calls_per_second)
        self._fetch_audit = FetchAuditRepository(database_path)
        self._quality = DataQualityRepository(database_path)
        self._raw_metadata = RawSnapshotRepository(database_path)

    def fetch_records(
        self,
        *,
        endpoint: str,
        dataset: str,
        parameters: Mapping[str, object],
        required_columns: set[str],
        fetcher: Callable[[], TabularFrame],
        schema_version: str,
        validator: Callable[[list[dict[str, object]]], None] | None = None,
        offline: bool = False,
        force_refresh: bool = False,
        secrets: Sequence[str] = (),
    ) -> tuple[list[dict[str, object]], datetime, bool]:
        fingerprint = request_fingerprint(endpoint, parameters)
        started_at = self._now()
        if not force_refresh:
            cached = self.cache.get(
                self.provider,
                endpoint,
                fingerprint,
                now=started_at,
                ttl_seconds=self.cache_ttl_seconds,
            )
            if cached is not None:
                completed_at = self._now()
                self._audit(
                    endpoint=endpoint,
                    fingerprint=fingerprint,
                    started_at=started_at,
                    completed_at=completed_at,
                    status=FetchStatus.CACHE_HIT,
                    row_count=len(cached),
                    retry_count=0,
                    schema_version=schema_version,
                )
                return cached, completed_at, True
        if offline:
            offline_error = OfflineCacheMissError(
                f"offline cache miss for {self.provider}.{endpoint} ({fingerprint[:12]})"
            )
            self._audit_failure(
                endpoint, fingerprint, started_at, offline_error, 0, schema_version, secrets
            )
            raise offline_error

        attempts = 0
        last_error: BaseException | None = None
        while attempts <= self.retry_count:
            try:
                self._limiter.wait()
                frame = self._call_with_timeout(fetcher)
                columns, records = frame_records(frame)
                fetched_at = self._now()
                raw_path, raw_hash = self.raw_store.write(
                    provider=self.provider,
                    dataset=dataset,
                    fetched_at=fetched_at,
                    request_fingerprint=fingerprint,
                    payload={"columns": columns, "records": records},
                )
                self._raw_metadata.insert(
                    provider=self.provider,
                    dataset=dataset,
                    fetch_date=fetched_at.date(),
                    request_fingerprint=fingerprint,
                    snapshot_content_hash=raw_hash,
                    relative_path=str(raw_path.relative_to(self.raw_store.root)),
                    fetched_at=fetched_at,
                    row_count=len(records),
                )
                missing = sorted(required_columns.difference(columns))
                if missing:
                    schema_error = ProviderSchemaError(
                        f"{endpoint} missing required columns: {', '.join(missing)}"
                    )
                    self._record_schema_issue(
                        dataset, fingerprint, schema_error, fetched_at, columns, schema_version
                    )
                    self._audit_failure(
                        endpoint,
                        fingerprint,
                        started_at,
                        schema_error,
                        attempts,
                        schema_version,
                        secrets,
                    )
                    raise schema_error
                if validator is not None:
                    try:
                        validator(records)
                    except (ProviderSchemaError, TypeError, ValueError) as validation_error:
                        validation_schema_error = ProviderSchemaError(
                            f"{endpoint} value validation failed: {validation_error}"
                        )
                        self._record_schema_issue(
                            dataset,
                            fingerprint,
                            validation_schema_error,
                            fetched_at,
                            columns,
                            schema_version,
                        )
                        self._audit_failure(
                            endpoint,
                            fingerprint,
                            started_at,
                            validation_schema_error,
                            attempts,
                            schema_version,
                            secrets,
                        )
                        raise validation_schema_error from validation_error
                self.cache.put(
                    self.provider,
                    endpoint,
                    fingerprint,
                    cached_at=fetched_at,
                    records=records,
                )
                self._audit(
                    endpoint=endpoint,
                    fingerprint=fingerprint,
                    started_at=started_at,
                    completed_at=fetched_at,
                    status=FetchStatus.SUCCESS,
                    row_count=len(records),
                    retry_count=attempts,
                    schema_version=schema_version,
                )
                return records, fetched_at, False
            except ProviderSchemaError:
                raise
            except Exception as error:
                last_error = error
                if attempts >= self.retry_count:
                    break
                self._sleeper(self.backoff_seconds * (2**attempts))
                attempts += 1

        assert last_error is not None
        error_type = classify_error(last_error)
        wrapped = error_type(sanitize_error(last_error, secrets))
        self._audit_failure(
            endpoint,
            fingerprint,
            started_at,
            wrapped,
            attempts,
            schema_version,
            secrets,
        )
        raise wrapped from last_error

    def _call_with_timeout(self, fetcher: Callable[[], TabularFrame]) -> TabularFrame:
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"{self.provider}-fetch")
        future = executor.submit(fetcher)
        try:
            return future.result(timeout=self.timeout_seconds)
        except FutureTimeoutError as error:
            future.cancel()
            raise ProviderTimeoutError(
                f"provider call exceeded {self.timeout_seconds:.1f}s timeout"
            ) from error
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _record_schema_issue(
        self,
        dataset: str,
        fingerprint: str,
        error: ProviderSchemaError,
        detected_at: datetime,
        actual_columns: list[str],
        schema_version: str,
    ) -> None:
        issue = DataQualityIssue(
            issue_id=content_hash(
                {
                    "dataset": dataset,
                    "fingerprint": fingerprint,
                    "error": str(error),
                    "detected_at": detected_at,
                }
            ),
            dataset=dataset,
            entity_key=fingerprint,
            issue_type="PROVIDER_SCHEMA_MISMATCH",
            severity=IssueSeverity.ERROR,
            detected_at=detected_at,
            details={
                "error": str(error),
                "actual_columns": actual_columns,
                "schema_version": schema_version,
            },
            source=self.provider,
            run_id=f"fetch-{fingerprint[:16]}",
        )
        self._quality.insert_many([issue])

    def _audit_failure(
        self,
        endpoint: str,
        fingerprint: str,
        started_at: datetime,
        error: Exception,
        retry_count: int,
        schema_version: str,
        secrets: Sequence[str],
    ) -> None:
        completed_at = self._now()
        status = (
            FetchStatus.UNAVAILABLE
            if isinstance(error, (ProviderUnavailableError, OfflineCacheMissError))
            else FetchStatus.FAILED
        )
        self._audit(
            endpoint=endpoint,
            fingerprint=fingerprint,
            started_at=started_at,
            completed_at=completed_at,
            status=status,
            row_count=0,
            retry_count=retry_count,
            schema_version=schema_version,
            error_type=type(error).__name__,
            error_message=sanitize_error(error, secrets),
        )

    def _audit(
        self,
        *,
        endpoint: str,
        fingerprint: str,
        started_at: datetime,
        completed_at: datetime,
        status: FetchStatus,
        row_count: int,
        retry_count: int,
        schema_version: str,
        error_type: str | None = None,
        error_message: str | None = None,
    ) -> None:
        self._fetch_audit.insert(
            SourceFetchRecord(
                provider=self.provider,
                endpoint=endpoint,
                request_fingerprint=fingerprint,
                started_at=started_at,
                completed_at=completed_at,
                status=status,
                row_count=row_count,
                error_type=error_type,
                error_message=error_message,
                retry_count=retry_count,
                schema_version=schema_version,
            )
        )
