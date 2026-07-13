from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, ClassVar, Generic, TypeVar, cast

from pydantic import BaseModel

from packages.data_core.database import connect, initialize_duckdb
from packages.data_core.models import (
    AdjustmentFactor,
    AnnouncementMetadata,
    CorporateAction,
    DailyBar,
    DataQualityIssue,
    FinancialStatementRecord,
    IndexConstituentVersion,
    SourceFetchRecord,
    StockMaster,
    TradingCalendarEntry,
)
from packages.data_core.utils import content_hash

ModelT = TypeVar("ModelT", bound=BaseModel)


def _payload(model: BaseModel) -> str:
    return model.model_dump_json()


def _version_id(model: BaseModel) -> str:
    return content_hash(model.model_dump(mode="json"))


def _model_from_payload(model_type: type[ModelT], payload: object) -> ModelT:
    if isinstance(payload, str):
        return model_type.model_validate_json(payload)
    return model_type.model_validate(payload)


class Repository(Generic[ModelT]):
    table: str
    model_type: type[ModelT]

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        initialize_duckdb(database_path)

    def _select(self, sql: str, parameters: Sequence[object] = ()) -> list[ModelT]:
        with connect(self.database_path, read_only=True) as connection:
            rows = connection.execute(sql, list(parameters)).fetchall()
        return [_model_from_payload(self.model_type, row[0]) for row in rows]


class TradingCalendarRepository(Repository[TradingCalendarEntry]):
    table = "trading_calendar"
    model_type = TradingCalendarEntry

    def insert_many(self, records: Iterable[TradingCalendarEntry]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                business_key = f"{item.market.value}:{item.trade_date.isoformat()}"
                connection.execute(
                    """
                    INSERT INTO trading_calendar VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        business_key,
                        item.market.value,
                        item.trade_date,
                        item.is_open,
                        item.source,
                        item.known_at,
                        _payload(item),
                    ],
                )
        return len(rows)

    def as_of(self, market: str, as_of_time: datetime) -> list[TradingCalendarEntry]:
        return self._select(
            """
            SELECT payload_json FROM trading_calendar
            WHERE market = ? AND known_at <= ?
            QUALIFY row_number() OVER (
                PARTITION BY business_key, source ORDER BY known_at DESC
            ) = 1
            ORDER BY trade_date, source
            """,
            [market, as_of_time],
        )


class IndexConstituentRepository(Repository[IndexConstituentVersion]):
    table = "index_constituents"
    model_type = IndexConstituentVersion

    def insert_many(self, records: Iterable[IndexConstituentVersion]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                business_key = (
                    f"{item.index_code}:{item.stock_code}:{item.effective_from.isoformat()}"
                )
                connection.execute(
                    """
                    INSERT INTO index_constituents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        business_key,
                        item.index_code,
                        item.stock_code,
                        item.effective_from,
                        item.effective_to,
                        item.announced_at,
                        item.source,
                        item.known_at,
                        _payload(item),
                    ],
                )
        return len(rows)

    def effective_as_of(
        self, index_code: str, effective_date: date, as_of_time: datetime
    ) -> list[IndexConstituentVersion]:
        return self._select(
            """
            SELECT payload_json FROM index_constituents
            WHERE index_code = ?
              AND effective_from <= ?
              AND (effective_to IS NULL OR effective_to >= ?)
              AND known_at <= ?
            QUALIFY row_number() OVER (
                PARTITION BY business_key, source ORDER BY known_at DESC
            ) = 1
            ORDER BY stock_code, source
            """,
            [index_code, effective_date, effective_date, as_of_time],
        )


class DailyBarRepository(Repository[DailyBar]):
    table = "daily_bars"
    model_type = DailyBar

    def insert_many(self, records: Iterable[DailyBar]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                business_key = (
                    f"{item.stock_code}:{item.trade_date.isoformat()}:{item.adjustment_type.value}"
                )
                connection.execute(
                    """
                    INSERT INTO daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        business_key,
                        item.stock_code,
                        item.trade_date,
                        item.adjustment_type.value,
                        item.source,
                        item.known_at,
                        item.quality_status.value,
                        _payload(item),
                    ],
                )
        return len(rows)

    def as_of(
        self,
        stock_code: str,
        as_of_time: datetime,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[DailyBar]:
        clauses = ["stock_code = ?", "known_at <= ?"]
        parameters: list[object] = [stock_code, as_of_time]
        if start_date is not None:
            clauses.append("trade_date >= ?")
            parameters.append(start_date)
        if end_date is not None:
            clauses.append("trade_date <= ?")
            parameters.append(end_date)
        return self._select(
            f"""
            SELECT payload_json FROM daily_bars
            WHERE {' AND '.join(clauses)}
            QUALIFY row_number() OVER (
                PARTITION BY business_key, source ORDER BY known_at DESC
            ) = 1
            ORDER BY trade_date, source
            """,
            parameters,
        )

    def all_latest(self) -> list[DailyBar]:
        return self._select(
            """
            SELECT payload_json FROM daily_bars
            QUALIFY row_number() OVER (
                PARTITION BY business_key, source ORDER BY known_at DESC
            ) = 1
            ORDER BY stock_code, trade_date, source
            """
        )


class AdjustmentFactorRepository(Repository[AdjustmentFactor]):
    table = "adjustment_factors"
    model_type = AdjustmentFactor

    def insert_many(self, records: Iterable[AdjustmentFactor]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                business_key = (
                    f"{item.stock_code}:{item.trade_date.isoformat()}:{item.factor_type.value}"
                )
                connection.execute(
                    """
                    INSERT INTO adjustment_factors VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        business_key,
                        item.stock_code,
                        item.trade_date,
                        item.factor_type.value,
                        item.source,
                        item.known_at,
                        _payload(item),
                    ],
                )
        return len(rows)


class FinancialRepository(Repository[FinancialStatementRecord]):
    table = "financial_records"
    model_type = FinancialStatementRecord

    def insert_many(self, records: Iterable[FinancialStatementRecord]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                business_key = ":".join(
                    [
                        item.stock_code,
                        item.report_period.isoformat(),
                        item.statement_type.value,
                        item.metric_name,
                    ]
                )
                connection.execute(
                    """
                    INSERT INTO financial_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        business_key,
                        item.stock_code,
                        item.report_period,
                        item.statement_type.value,
                        item.metric_name,
                        item.revision_no,
                        item.source,
                        item.known_at,
                        _payload(item),
                    ],
                )
        return len(rows)

    def as_of(self, stock_code: str, as_of_time: datetime) -> list[FinancialStatementRecord]:
        return self._select(
            """
            SELECT payload_json FROM financial_records
            WHERE stock_code = ? AND known_at <= ?
            QUALIFY row_number() OVER (
                PARTITION BY business_key, source
                ORDER BY revision_no DESC, known_at DESC
            ) = 1
            ORDER BY report_period, statement_type, metric_name, source
            """,
            [stock_code, as_of_time],
        )


class AnnouncementRepository(Repository[AnnouncementMetadata]):
    table = "announcement_metadata"
    model_type = AnnouncementMetadata

    def insert_many(self, records: Iterable[AnnouncementMetadata]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                connection.execute(
                    """
                    INSERT INTO announcement_metadata VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        item.announcement_id,
                        item.announcement_id,
                        item.stock_code,
                        item.published_time,
                        item.revision_of,
                        item.source,
                        item.known_at,
                        _payload(item),
                    ],
                )
        return len(rows)

    def as_of(self, stock_code: str, as_of_time: datetime) -> list[AnnouncementMetadata]:
        return self._select(
            """
            SELECT payload_json FROM announcement_metadata
            WHERE stock_code = ? AND known_at <= ?
            QUALIFY row_number() OVER (
                PARTITION BY business_key, source ORDER BY known_at DESC
            ) = 1
            ORDER BY published_time, source
            """,
            [stock_code, as_of_time],
        )


class CorporateActionRepository(Repository[CorporateAction]):
    table = "corporate_actions"
    model_type = CorporateAction

    def insert_many(self, records: Iterable[CorporateAction]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                business_key = (
                    f"{item.stock_code}:{item.action_type.value}:{item.announcement_date}"
                )
                connection.execute(
                    """
                    INSERT INTO corporate_actions VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        business_key,
                        item.stock_code,
                        item.action_type.value,
                        item.announcement_date,
                        item.source,
                        item.known_at,
                        _payload(item),
                    ],
                )
        return len(rows)


class StockMasterRepository(Repository[StockMaster]):
    table = "stock_master"
    model_type = StockMaster

    def insert_many(self, records: Iterable[StockMaster]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                connection.execute(
                    """
                    INSERT INTO stock_master VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (version_id) DO NOTHING
                    """,
                    [
                        _version_id(item),
                        item.stock_code,
                        item.stock_code,
                        item.market.value,
                        item.source,
                        item.known_at,
                        item.quality_status.value,
                        _payload(item),
                    ],
                )
        return len(rows)


class DataQualityRepository(Repository[DataQualityIssue]):
    table = "data_quality_issues"
    model_type = DataQualityIssue

    def insert_many(self, records: Iterable[DataQualityIssue]) -> int:
        rows = list(records)
        with connect(self.database_path) as connection:
            for item in rows:
                connection.execute(
                    """
                    INSERT INTO data_quality_issues VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (issue_id) DO NOTHING
                    """,
                    [
                        item.issue_id,
                        item.dataset,
                        item.entity_key,
                        item.issue_type,
                        item.severity.value,
                        item.detected_at,
                        item.source,
                        item.run_id,
                        _payload(item),
                    ],
                )
        return len(rows)

    def counts(self) -> dict[str, int]:
        with connect(self.database_path, read_only=True) as connection:
            rows = connection.execute(
                "SELECT issue_type, count(*) FROM data_quality_issues GROUP BY issue_type"
            ).fetchall()
        return {str(issue_type): int(count) for issue_type, count in rows}


class FetchAuditRepository(Repository[SourceFetchRecord]):
    table = "source_fetch_records"
    model_type = SourceFetchRecord

    def insert(self, record: SourceFetchRecord) -> None:
        fetch_id = _version_id(record)
        with connect(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO source_fetch_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (fetch_id) DO NOTHING
                """,
                [
                    fetch_id,
                    record.provider,
                    record.endpoint,
                    record.request_fingerprint,
                    record.started_at,
                    record.completed_at,
                    record.status.value,
                    record.row_count,
                    record.error_type,
                    record.retry_count,
                    record.schema_version,
                    _payload(record),
                ],
            )

    def latest(self) -> list[SourceFetchRecord]:
        return self._select(
            """
            SELECT payload_json FROM source_fetch_records
            QUALIFY row_number() OVER (
                PARTITION BY provider, endpoint
                ORDER BY completed_at DESC,
                    CASE WHEN status = 'CACHE_HIT' THEN 1 ELSE 0 END DESC,
                    fetch_id DESC
            ) = 1
            ORDER BY provider, endpoint
            """
        )


class RawSnapshotRepository:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        initialize_duckdb(database_path)

    def insert(
        self,
        *,
        provider: str,
        dataset: str,
        fetch_date: date,
        request_fingerprint: str,
        snapshot_content_hash: str,
        relative_path: str,
        fetched_at: datetime,
        row_count: int,
    ) -> None:
        snapshot_id = content_hash(
            {
                "provider": provider,
                "dataset": dataset,
                "request_fingerprint": request_fingerprint,
                "content_hash": snapshot_content_hash,
            }
        )
        with connect(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO raw_snapshot_metadata VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (snapshot_id) DO NOTHING
                """,
                [
                    snapshot_id,
                    provider,
                    dataset,
                    fetch_date,
                    request_fingerprint,
                    snapshot_content_hash,
                    relative_path,
                    fetched_at,
                    row_count,
                ],
            )


class DataCatalogRepository:
    TABLES: ClassVar[dict[str, tuple[str, str, str]]] = {
        "calendar": ("trading_calendar", "trade_date", "market"),
        "csi300": ("index_constituents", "effective_from", "stock_code"),
        "daily-bars": ("daily_bars", "trade_date", "stock_code"),
        "financials": ("financial_records", "report_period", "stock_code"),
        "announcements": ("announcement_metadata", "published_time", "stock_code"),
        "stocks": ("stock_master", "known_at", "stock_code"),
    }
    REQUIRED_FIELDS: ClassVar[dict[str, tuple[str, ...]]] = {
        "calendar": ("trade_date", "market", "is_open", "source", "known_at"),
        "csi300": (
            "index_code",
            "stock_code",
            "effective_from",
            "source",
            "known_at",
        ),
        "daily-bars": (
            "stock_code",
            "trade_date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "source",
            "known_at",
        ),
        "financials": (
            "stock_code",
            "report_period",
            "statement_type",
            "metric_name",
            "source",
            "known_at",
        ),
        "announcements": (
            "announcement_id",
            "stock_code",
            "title",
            "published_time",
            "official_url",
            "source",
            "known_at",
        ),
        "stocks": ("stock_code", "stock_name", "market", "source", "known_at"),
    }

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        initialize_duckdb(database_path)

    def coverage(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        with connect(self.database_path, read_only=True) as connection:
            for dataset, (table, date_column, entity_column) in self.TABLES.items():
                row = connection.execute(
                    f"""
                    SELECT min({date_column}), max({date_column}),
                           count(DISTINCT {entity_column}), count(*)
                    FROM {table}
                    """
                ).fetchone()
                source_rows = connection.execute(
                    f"SELECT source, count(*) FROM {table} GROUP BY source ORDER BY source"
                ).fetchall()
                quality_rows: list[tuple[object, object]] = []
                if table in {"daily_bars", "stock_master"}:
                    quality_rows = cast(
                        list[tuple[object, object]],
                        connection.execute(
                            f"""
                            SELECT quality_status, count(*) FROM {table}
                            GROUP BY quality_status ORDER BY quality_status
                            """
                        ).fetchall(),
                    )
                payload_rows = connection.execute(
                    f"SELECT payload_json FROM {table}"
                ).fetchall()
                payloads = [
                    json.loads(item[0]) if isinstance(item[0], str) else item[0]
                    for item in payload_rows
                ]
                required_fields = self.REQUIRED_FIELDS[dataset]
                total_cells = len(payloads) * len(required_fields)
                missing_cells = sum(
                    1
                    for payload in payloads
                    for field in required_fields
                    if payload.get(field) in {None, ""}
                )
                result.append(
                    {
                        "dataset": dataset,
                        "start": row[0].isoformat() if row and row[0] is not None else None,
                        "end": row[1].isoformat() if row and row[1] is not None else None,
                        "entities": int(row[2]) if row else 0,
                        "rows": int(row[3]) if row else 0,
                        "missing_rate": (
                            round(missing_cells / total_cells, 6) if total_cells else None
                        ),
                        "sources": {str(key): int(value) for key, value in source_rows},
                        "quality_status": {
                            str(key): int(str(value)) for key, value in quality_rows
                        },
                    }
                )
        return result

    def show(self, dataset: str, limit: int) -> list[dict[str, Any]]:
        if dataset not in self.TABLES:
            raise ValueError(f"unsupported dataset: {dataset}")
        table = self.TABLES[dataset][0]
        with connect(self.database_path, read_only=True) as connection:
            rows = connection.execute(
                f"SELECT payload_json FROM {table} LIMIT ?", [limit]
            ).fetchall()
        return [json.loads(row[0]) if isinstance(row[0], str) else row[0] for row in rows]
