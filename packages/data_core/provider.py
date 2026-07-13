from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Protocol

from packages.data_core.models import Evidence, FixtureBundle, MarketSnapshot


class DataProvider(Protocol):
    """Replaceable point-in-time data provider boundary."""

    def evidence_as_of(self, stock_code: str, as_of_time: datetime) -> list[Evidence]: ...

    def snapshots_as_of(self, as_of_time: datetime) -> list[MarketSnapshot]: ...


class MockDataProvider:
    """Fixture-backed provider used only by tests and the deterministic demo."""

    def __init__(self, fixture_path: Path) -> None:
        self._bundle = FixtureBundle.model_validate_json(fixture_path.read_text(encoding="utf-8"))

    def evidence_as_of(self, stock_code: str, as_of_time: datetime) -> list[Evidence]:
        return [
            item
            for item in self._bundle.evidence
            if item.stock_code == stock_code and item.known_at <= as_of_time
        ]

    def snapshots_as_of(self, as_of_time: datetime) -> list[MarketSnapshot]:
        available_evidence_ids = {
            item.evidence_id for item in self._bundle.evidence if item.known_at <= as_of_time
        }
        return [
            snapshot
            for snapshot in self._bundle.snapshots
            if snapshot.as_of_time <= as_of_time
            and set(snapshot.evidence_ids).issubset(available_evidence_ids)
        ]


def fixture_schema() -> str:
    """Expose the fixture schema for diagnostics without touching business logic."""
    return json.dumps(FixtureBundle.model_json_schema(), ensure_ascii=False)
