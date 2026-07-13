from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import duckdb

MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        1,
        "phase_0_1_metadata",
        """
        CREATE TABLE IF NOT EXISTS schema_metadata (
            component VARCHAR PRIMARY KEY,
            version INTEGER NOT NULL
        );
        INSERT OR REPLACE INTO schema_metadata VALUES ('phase_0_1', 1);
        """,
    ),
    (
        2,
        "phase_2_data_foundation",
        """
        CREATE TABLE IF NOT EXISTS raw_snapshot_metadata (
            snapshot_id VARCHAR PRIMARY KEY,
            provider VARCHAR NOT NULL,
            dataset VARCHAR NOT NULL,
            fetch_date DATE NOT NULL,
            request_fingerprint VARCHAR NOT NULL,
            content_hash VARCHAR NOT NULL,
            relative_path VARCHAR NOT NULL,
            fetched_at TIMESTAMPTZ NOT NULL,
            row_count BIGINT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS trading_calendar (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            market VARCHAR NOT NULL,
            trade_date DATE NOT NULL,
            is_open BOOLEAN NOT NULL,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            payload_json JSON NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_calendar_pit
            ON trading_calendar(market, trade_date, known_at);

        CREATE TABLE IF NOT EXISTS index_constituents (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            index_code VARCHAR NOT NULL,
            stock_code VARCHAR NOT NULL,
            effective_from DATE NOT NULL,
            effective_to DATE,
            announced_at TIMESTAMPTZ,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            payload_json JSON NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_constituents_pit
            ON index_constituents(index_code, effective_from, effective_to, known_at);

        CREATE TABLE IF NOT EXISTS daily_bars (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            stock_code VARCHAR NOT NULL,
            trade_date DATE NOT NULL,
            adjustment_type VARCHAR NOT NULL,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            quality_status VARCHAR NOT NULL,
            payload_json JSON NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_daily_bars_pit
            ON daily_bars(stock_code, trade_date, known_at);

        CREATE TABLE IF NOT EXISTS adjustment_factors (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            stock_code VARCHAR NOT NULL,
            trade_date DATE NOT NULL,
            factor_type VARCHAR NOT NULL,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            payload_json JSON NOT NULL
        );

        CREATE TABLE IF NOT EXISTS financial_records (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            stock_code VARCHAR NOT NULL,
            report_period DATE NOT NULL,
            statement_type VARCHAR NOT NULL,
            metric_name VARCHAR NOT NULL,
            revision_no INTEGER NOT NULL,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            payload_json JSON NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_financial_pit
            ON financial_records(stock_code, report_period, known_at);

        CREATE TABLE IF NOT EXISTS announcement_metadata (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            announcement_id VARCHAR NOT NULL,
            stock_code VARCHAR NOT NULL,
            published_time TIMESTAMPTZ NOT NULL,
            revision_of VARCHAR,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            payload_json JSON NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_announcements_pit
            ON announcement_metadata(stock_code, published_time, known_at);

        CREATE TABLE IF NOT EXISTS corporate_actions (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            stock_code VARCHAR NOT NULL,
            action_type VARCHAR NOT NULL,
            announcement_date DATE NOT NULL,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            payload_json JSON NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stock_master (
            version_id VARCHAR PRIMARY KEY,
            business_key VARCHAR NOT NULL,
            stock_code VARCHAR NOT NULL,
            market VARCHAR NOT NULL,
            source VARCHAR NOT NULL,
            known_at TIMESTAMPTZ NOT NULL,
            quality_status VARCHAR NOT NULL,
            payload_json JSON NOT NULL
        );

        CREATE TABLE IF NOT EXISTS data_quality_issues (
            issue_id VARCHAR PRIMARY KEY,
            dataset VARCHAR NOT NULL,
            entity_key VARCHAR NOT NULL,
            issue_type VARCHAR NOT NULL,
            severity VARCHAR NOT NULL,
            detected_at TIMESTAMPTZ NOT NULL,
            source VARCHAR NOT NULL,
            run_id VARCHAR NOT NULL,
            payload_json JSON NOT NULL
        );

        CREATE TABLE IF NOT EXISTS source_fetch_records (
            fetch_id VARCHAR PRIMARY KEY,
            provider VARCHAR NOT NULL,
            endpoint VARCHAR NOT NULL,
            request_fingerprint VARCHAR NOT NULL,
            started_at TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ NOT NULL,
            status VARCHAR NOT NULL,
            row_count BIGINT NOT NULL,
            error_type VARCHAR,
            retry_count INTEGER NOT NULL,
            schema_version VARCHAR NOT NULL,
            payload_json JSON NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_fetch_provider_time
            ON source_fetch_records(provider, completed_at);
        """,
    ),
)


@contextmanager
def connect(path: Path, *, read_only: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(path), read_only=read_only)
    try:
        yield connection
    finally:
        connection.close()


def initialize_duckdb(path: Path) -> None:
    """Create or migrate the local metadata store without manual SQL steps."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name VARCHAR NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL
            )
            """
        )
        applied = {
            row[0]
            for row in connection.execute("SELECT version FROM schema_migrations").fetchall()
        }
        for version, name, sql in MIGRATIONS:
            if version in applied:
                continue
            connection.execute("BEGIN TRANSACTION")
            try:
                connection.execute(sql)
                connection.execute(
                    "INSERT INTO schema_migrations VALUES (?, ?, ?)",
                    [version, name, datetime.now(UTC)],
                )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise


def current_schema_version(path: Path) -> int:
    initialize_duckdb(path)
    with connect(path, read_only=True) as connection:
        result = connection.execute("SELECT max(version) FROM schema_migrations").fetchone()
    return int(result[0]) if result and result[0] is not None else 0
