import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from packages.data_core.providers.akshare import AKShareProvider
from packages.data_core.providers.base import ProviderRuntime
from packages.data_core.storage import ProviderCache, RawSnapshotStore

pytestmark = [
    pytest.mark.network,
    pytest.mark.skipif(
        os.getenv("AEGIS_RUN_NETWORK_TESTS") != "1",
        reason="set AEGIS_RUN_NETWORK_TESTS=1 to permit provider network calls",
    ),
]


def test_minimal_akshare_stock_list_fetch(tmp_path: Path) -> None:
    runtime = ProviderRuntime(
        provider="akshare",
        database_path=tmp_path / "aegis.duckdb",
        raw_store=RawSnapshotStore(tmp_path / "raw"),
        cache=ProviderCache(tmp_path / "cache"),
        timeout_seconds=30,
        retry_count=1,
        backoff_seconds=0.5,
        calls_per_second=1,
        cache_ttl_seconds=3600,
    )

    envelope = AKShareProvider(runtime).stock_list(as_of_time=datetime.now(UTC))

    assert envelope.data
    assert all(item.source == "akshare" for item in envelope.data)
