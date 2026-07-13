from __future__ import annotations

from datetime import datetime

from packages.data_core.models import Evidence
from packages.portfolio_core.models import PaperOrder


def assert_point_in_time(evidence: list[Evidence], as_of_time: datetime) -> None:
    future_ids = [item.evidence_id for item in evidence if item.known_at > as_of_time]
    if future_ids:
        raise ValueError(f"future evidence detected: {future_ids}")


def assert_next_session_execution(order: PaperOrder) -> None:
    if order.earliest_execution_time <= order.signal_time:
        raise ValueError("same-session paper execution is forbidden")
