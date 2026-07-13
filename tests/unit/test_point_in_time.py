from datetime import datetime
from pathlib import Path

from packages.data_core.provider import MockDataProvider

FIXTURE = Path(__file__).resolve().parents[2] / "demo_fixtures" / "market_scenario.json"


def test_future_evidence_is_filtered() -> None:
    provider = MockDataProvider(FIXTURE)
    cutoff = datetime.fromisoformat("2026-07-10T15:30:00+08:00")

    evidence = provider.evidence_as_of("600000.SH", cutoff)

    assert {item.evidence_id for item in evidence} == {"EVD-DEMO-001", "EVD-DEMO-002"}
    assert all(item.known_at <= cutoff for item in evidence)


def test_snapshot_requires_all_evidence_to_be_known() -> None:
    provider = MockDataProvider(FIXTURE)
    too_early = datetime.fromisoformat("2026-07-10T08:00:00+08:00")

    assert provider.snapshots_as_of(too_early) == []
