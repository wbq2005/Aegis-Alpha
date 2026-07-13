from __future__ import annotations

from packages.agent_core.llm import LLMProvider
from packages.quant_core.models import ResolvedDecision


class ResearchOrchestrator:
    """Small framework-neutral seam; LangGraph may adapt this in a later phase."""

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    def explain(self, decision: ResolvedDecision) -> str:
        facts = [
            f"短线动作由规则确定为 {decision.short_action.value}",
            f"长线动作由规则确定为 {decision.long_action.value}",
            f"最终动作由冲突规则确定为 {decision.final_action.value}",
        ]
        return self._llm.explain(facts, decision.risk_warnings)
