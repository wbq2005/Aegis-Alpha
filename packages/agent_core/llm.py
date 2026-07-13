from __future__ import annotations

from typing import Protocol


class LLMProvider(Protocol):
    """Text-only boundary: deterministic code owns every numeric decision."""

    def explain(self, facts: list[str], risk_warnings: list[str]) -> str: ...


class MockLLMProvider:
    """Deterministic template that proves the LLM boundary without network calls."""

    def explain(self, facts: list[str], risk_warnings: list[str]) -> str:
        fact_text = "；".join(facts)
        risk_text = "；".join(risk_warnings)
        return f"确定性规则摘要：{fact_text}。风险说明：{risk_text}。"
