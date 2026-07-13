from datetime import datetime
from decimal import Decimal

from packages.quant_core.models import Action, ConflictLevel, Horizon, HorizonDecision
from packages.quant_core.rules import DeterministicRuleEngine


def decision(horizon: Horizon, action: Action, weight: str) -> HorizonDecision:
    return HorizonDecision(
        stock_code="600000.SH",
        horizon=horizon,
        action=action,
        as_of_time=datetime.fromisoformat("2026-07-10T15:30:00+08:00"),
        confidence=Decimal("0.8"),
        target_weight=Decimal(weight),
        trigger_conditions=["trigger"],
        invalidation_conditions=["invalidate"],
        risk_warnings=["risk"],
        evidence_ids=["EVD-1"],
    )


def test_short_buy_long_avoid_is_downgraded() -> None:
    engine = DeterministicRuleEngine()
    decisions = [
        decision(Horizon.SHORT, Action.BUY, "0.10"),
        decision(Horizon.LONG, Action.AVOID, "0"),
    ]

    result = engine.resolve(decisions)

    assert result.conflict_level is ConflictLevel.HIGH
    assert result.final_action is Action.PROBE
    assert result.total_target_weight == Decimal("0.05")
