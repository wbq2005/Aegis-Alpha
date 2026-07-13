from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from packages.data_core.models import ProviderHealthStatus
from packages.data_core.providers.akshare import AKShareProvider
from packages.data_core.providers.base import (
    ProviderError,
    ProviderPermissionError,
    ProviderRuntime,
    ProviderSchemaError,
)
from packages.data_core.providers.tushare import TushareProvider
from packages.data_core.repositories import DataQualityRepository, FetchAuditRepository
from packages.data_core.storage import ProviderCache, RawSnapshotStore

NOW = datetime(2025, 7, 1, 8, tzinfo=UTC)


class FakeFrame:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows
        self._columns = list(rows[0]) if rows else []

    @property
    def columns(self) -> list[str]:
        return self._columns

    def to_dict(self, orient: str) -> list[dict[str, object]]:
        assert orient == "records"
        return self._rows


class FakeAKShare:
    def __init__(self, stock_rows: list[dict[str, object]]) -> None:
        self.stock_rows = stock_rows
        self.stock_calls = 0

    def stock_info_a_code_name(self) -> FakeFrame:
        self.stock_calls += 1
        return FakeFrame(self.stock_rows)

    def stock_zh_a_hist(self, **_: object) -> FakeFrame:
        return FakeFrame(
            [
                {
                    "日期": "2025-06-30",
                    "股票代码": "600000",
                    "开盘": 10.0,
                    "收盘": 10.1,
                    "最高": 10.2,
                    "最低": 9.9,
                    "成交量": 1234,
                    "成交额": 1234000,
                    "涨跌幅": 1.0,
                }
            ]
        )

    def tool_trade_date_hist_sina(self) -> FakeFrame:
        return FakeFrame([{"trade_date": "2025-06-30"}])

    def index_stock_cons(self, symbol: str) -> FakeFrame:
        assert symbol == "000300"
        return FakeFrame([{"品种代码": "600000", "品种名称": "浦发银行", "纳入日期": "2005-04-08"}])

    def stock_zh_a_disclosure_report_cninfo(self, **_: object) -> FakeFrame:
        return FakeFrame(
            [
                {
                    "代码": "600000",
                    "简称": "浦发银行",
                    "公告标题": "2024 年年度报告",
                    "公告时间": "2025-03-29",
                    "公告链接": "https://www.cninfo.com.cn/example/announcement",
                }
            ]
        )


class FailingAKShare(FakeAKShare):
    def stock_info_a_code_name(self) -> FakeFrame:
        self.stock_calls += 1
        raise ConnectionError("temporary upstream failure")


def runtime(tmp_path: Path, *, retries: int = 0) -> ProviderRuntime:
    database = tmp_path / "aegis.duckdb"
    return ProviderRuntime(
        provider="akshare",
        database_path=database,
        raw_store=RawSnapshotStore(tmp_path / "raw"),
        cache=ProviderCache(tmp_path / "cache"),
        timeout_seconds=1,
        retry_count=retries,
        backoff_seconds=0,
        calls_per_second=1000,
        cache_ttl_seconds=3600,
        now=lambda: NOW,
        sleeper=lambda _: None,
    )


def test_akshare_fixture_mapping_normalizes_units_and_codes(tmp_path) -> None:
    client = FakeAKShare([{"code": "600000", "name": "浦发银行"}])
    provider = AKShareProvider(runtime(tmp_path), client_factory=lambda: client, now=lambda: NOW)

    envelope = provider.daily_bars(
        "600000.SH",
        date(2025, 6, 30),
        date(2025, 6, 30),
        as_of_time=NOW,
    )

    assert envelope.data[0].stock_code == "600000.SH"
    assert envelope.data[0].volume == Decimal("123400")
    assert envelope.data[0].known_at.date() == date(2025, 6, 30)


def test_cninfo_adapter_keeps_metadata_and_official_link_only(tmp_path) -> None:
    client = FakeAKShare([{"code": "600000", "name": "浦发银行"}])
    provider = AKShareProvider(runtime(tmp_path), client_factory=lambda: client, now=lambda: NOW)

    envelope = provider.announcements(
        "600000.SH",
        date(2025, 3, 1),
        date(2025, 3, 31),
        as_of_time=NOW,
    )

    assert envelope.data[0].stock_code == "600000.SH"
    assert envelope.data[0].official_url.startswith("https://www.cninfo.com.cn/")
    assert envelope.data[0].source == "cninfo-via-akshare"
    assert "body" not in envelope.data[0].model_dump()


def test_akshare_missing_column_fails_and_records_quality_issue(tmp_path) -> None:
    client = FakeAKShare([{"code": "600000"}])
    provider = AKShareProvider(runtime(tmp_path), client_factory=lambda: client, now=lambda: NOW)

    with pytest.raises(ProviderSchemaError):
        provider.stock_list(as_of_time=NOW)

    counts = DataQualityRepository(tmp_path / "aegis.duckdb").counts()
    assert counts["PROVIDER_SCHEMA_MISMATCH"] == 1


def test_tushare_without_token_is_gracefully_unavailable(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    provider = TushareProvider(runtime(tmp_path), token=None, now=lambda: NOW)

    health = provider.health()

    assert health.status is ProviderHealthStatus.UNAVAILABLE
    assert "TUSHARE_TOKEN" in health.detail


def test_cache_hit_avoids_second_provider_request(tmp_path) -> None:
    client = FakeAKShare([{"code": "600000", "name": "浦发银行"}])
    provider = AKShareProvider(runtime(tmp_path), client_factory=lambda: client, now=lambda: NOW)

    provider.stock_list(as_of_time=NOW)
    provider.stock_list(as_of_time=NOW)

    assert client.stock_calls == 1
    assert FetchAuditRepository(tmp_path / "aegis.duckdb").latest()[0].status.value == "CACHE_HIT"


def test_retry_count_is_bounded(tmp_path) -> None:
    client = FailingAKShare([])
    provider = AKShareProvider(
        runtime(tmp_path, retries=2), client_factory=lambda: client, now=lambda: NOW
    )

    with pytest.raises(ProviderError):
        provider.stock_list(as_of_time=NOW)

    assert client.stock_calls == 3
    assert FetchAuditRepository(tmp_path / "aegis.duckdb").latest()[0].retry_count == 2


def test_tushare_token_is_redacted_from_failure_audit(tmp_path) -> None:
    token = "secret-token-must-not-leak"

    class DeniedTushare:
        def trade_cal(self, **_: object) -> FakeFrame:
            raise RuntimeError(f"token {token} 权限不足")

    tushare_runtime = ProviderRuntime(
        provider="tushare",
        database_path=tmp_path / "aegis.duckdb",
        raw_store=RawSnapshotStore(tmp_path / "raw"),
        cache=ProviderCache(tmp_path / "cache"),
        timeout_seconds=1,
        retry_count=0,
        backoff_seconds=0,
        calls_per_second=1000,
        cache_ttl_seconds=3600,
        now=lambda: NOW,
        sleeper=lambda _: None,
    )
    provider = TushareProvider(
        tushare_runtime,
        token=token,
        client_factory=lambda _: DeniedTushare(),
        now=lambda: NOW,
    )

    with pytest.raises(ProviderPermissionError):
        provider.trading_calendar(
            date(2025, 6, 1), date(2025, 6, 30), as_of_time=NOW
        )

    audit_json = FetchAuditRepository(tmp_path / "aegis.duckdb").latest()[0].model_dump_json()
    assert token not in audit_json
    assert "REDACTED" in audit_json
