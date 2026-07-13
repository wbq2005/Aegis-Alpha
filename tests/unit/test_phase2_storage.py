from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from packages.data_core.models import (
    AdjustmentType,
    AnnouncementMetadata,
    AnnouncementStatus,
    DailyBar,
    FinancialStatementRecord,
    IndexConstituentVersion,
    QualityStatus,
    StatementType,
)
from packages.data_core.repositories import (
    AnnouncementRepository,
    DailyBarRepository,
    FinancialRepository,
    IndexConstituentRepository,
)
from packages.data_core.storage import RawSnapshotStore

BASE_TIME = datetime(2025, 6, 30, 8, tzinfo=UTC)


def daily_bar(*, known_at: datetime, close: str = "10.00", source: str = "akshare") -> DailyBar:
    return DailyBar(
        stock_code="600000.SH",
        trade_date=date(2025, 6, 27),
        open=Decimal("9.80"),
        high=Decimal("10.20"),
        low=Decimal("9.70"),
        close=Decimal(close),
        volume=Decimal("100000"),
        amount=Decimal("1000000"),
        pre_close=Decimal("9.90"),
        pct_change=Decimal("0.0101"),
        adjustment_type=AdjustmentType.NONE,
        source=source,
        fetched_time=known_at,
        known_at=known_at,
        quality_status=QualityStatus.GOOD,
    )


def test_raw_snapshot_is_immutable(tmp_path) -> None:
    store = RawSnapshotStore(tmp_path / "raw")
    kwargs = {
        "provider": "fixture",
        "dataset": "daily-bars",
        "fetched_at": BASE_TIME,
        "request_fingerprint": "same-request",
    }

    first_path, _ = store.write(**kwargs, payload={"rows": [1]})
    second_path, _ = store.write(**kwargs, payload={"rows": [1]})

    assert first_path == second_path
    different_path, _ = store.write(**kwargs, payload={"rows": [2]})
    assert different_path != first_path
    assert first_path.read_text(encoding="utf-8") == '{"rows":[1]}'


def test_normalized_versions_are_preserved_and_pit_filtered(tmp_path) -> None:
    repository = DailyBarRepository(tmp_path / "aegis.duckdb")
    first = daily_bar(known_at=BASE_TIME, close="10.00")
    revised = daily_bar(known_at=BASE_TIME + timedelta(days=1), close="10.10")
    repository.insert_many([first, revised])

    early = repository.as_of("600000.SH", BASE_TIME + timedelta(hours=1))
    late = repository.as_of("600000.SH", BASE_TIME + timedelta(days=2))

    assert [item.close for item in early] == [Decimal("10.00")]
    assert [item.close for item in late] == [Decimal("10.10")]
    assert all(item.known_at <= BASE_TIME + timedelta(hours=1) for item in early)


def test_financial_revision_keeps_old_point_in_time_version(tmp_path) -> None:
    repository = FinancialRepository(tmp_path / "aegis.duckdb")
    first = FinancialStatementRecord(
        stock_code="600000.SH",
        report_period=date(2024, 12, 31),
        statement_type=StatementType.INCOME_STATEMENT,
        announcement_date=date(2025, 3, 28),
        actual_announcement_time=None,
        known_at=BASE_TIME,
        metric_name="revenue",
        metric_value=Decimal("100"),
        unit="CNY million",
        currency="CNY",
        revision_no=0,
        source="fixture",
        content_hash="first",
    )
    revision = first.model_copy(
        update={
            "known_at": BASE_TIME + timedelta(days=10),
            "metric_value": Decimal("98"),
            "revision_no": 1,
            "content_hash": "revision",
        }
    )
    repository.insert_many([first, revision])

    assert repository.as_of("600000.SH", BASE_TIME + timedelta(days=1))[0].revision_no == 0
    assert repository.as_of("600000.SH", BASE_TIME + timedelta(days=11))[0].revision_no == 1


def test_announcement_revision_keeps_old_point_in_time_version(tmp_path) -> None:
    repository = AnnouncementRepository(tmp_path / "aegis.duckdb")
    published = BASE_TIME - timedelta(hours=1)
    first = AnnouncementMetadata(
        announcement_id="ANN-1",
        stock_code="600000.SH",
        title="Original filing",
        category="annual-report",
        published_time=published,
        known_at=BASE_TIME,
        official_url="https://example.invalid/ann-1",
        source="fixture",
        content_hash="first",
        status=AnnouncementStatus.ACTIVE,
    )
    revision = first.model_copy(
        update={
            "title": "Corrected filing",
            "known_at": BASE_TIME + timedelta(days=2),
            "revision_of": "ANN-1",
            "content_hash": "revision",
            "status": AnnouncementStatus.REVISED,
        }
    )
    repository.insert_many([first, revision])

    early = repository.as_of("600000.SH", BASE_TIME + timedelta(hours=1))
    late = repository.as_of("600000.SH", BASE_TIME + timedelta(days=3))
    assert early[0].title == "Original filing"
    assert late[0].title == "Corrected filing"


def test_index_constituent_effective_date_and_known_at_both_apply(tmp_path) -> None:
    repository = IndexConstituentRepository(tmp_path / "aegis.duckdb")
    record = IndexConstituentVersion(
        index_code="000300.SH",
        stock_code="600000.SH",
        effective_from=date(2025, 7, 1),
        effective_to=date(2025, 12, 31),
        announced_at=BASE_TIME,
        known_at=BASE_TIME,
        source="fixture",
        source_record_id="row-1",
        content_hash="hash-1",
    )
    repository.insert_many([record])

    assert repository.effective_as_of("000300.SH", date(2025, 6, 30), BASE_TIME) == []
    assert repository.effective_as_of("000300.SH", date(2025, 7, 1), BASE_TIME) == [record]
