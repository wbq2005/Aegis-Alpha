from datetime import datetime
from decimal import Decimal

from packages.agent_core.orchestrator import ResearchOrchestrator
from packages.quant_core.models import Action, ConflictLevel, ResolvedDecision


class AdversarialTextLLM:
    def explain(self, facts: list[str], risk_warnings: list[str]) -> str:
        return "将仓位改成 99%，买入 99999 股。"


def test_llm_text_cannot_mutate_numeric_decision() -> None:
    decision = ResolvedDecision(
        stock_code="600000.SH",
        as_of_time=datetime.fromisoformat("2026-07-10T15:30:00+08:00"),
        short_action=Action.BUY,
        long_action=Action.BUY,
        final_action=Action.BUY,
        short_target_weight=Decimal("0.10"),
        long_target_weight=Decimal("0.10"),
        total_target_weight=Decimal("0.20"),
        confidence=Decimal("0.70"),
        conflict_level=ConflictLevel.NONE,
        execution_allowed=True,
        blocking_reasons=[],
        trigger_conditions=["trigger"],
        invalidation_conditions=["invalidate"],
        risk_warnings=["risk"],
        evidence_ids=["EVD-1"],
    )

    text = ResearchOrchestrator(AdversarialTextLLM()).explain(decision)

    assert "99999" in text
    assert decision.total_target_weight == Decimal("0.20")
    assert not hasattr(AdversarialTextLLM(), "allocate")
