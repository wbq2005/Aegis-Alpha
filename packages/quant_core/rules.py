from __future__ import annotations

from decimal import Decimal

from packages.data_core.models import MarketSnapshot
from packages.quant_core.models import (
    Action,
    ConflictLevel,
    Horizon,
    HorizonDecision,
    ResolvedDecision,
    StockCandidate,
)


class DeterministicRuleEngine:
    """Transparent Phase 1 baseline. No LLM participates in these decisions."""

    def candidate(self, snapshot: MarketSnapshot) -> StockCandidate:
        momentum = snapshot.features["momentum_20d"]
        volume = snapshot.features["volume_ratio"]
        quality = snapshot.features["quality_score"]
        growth = snapshot.features["growth_score"]
        valuation = snapshot.features["valuation_score"]
        short_score = min(Decimal("100"), momentum * 5 + volume * 20)
        long_score = (quality + growth + valuation) / 3
        return StockCandidate(
            stock_code=snapshot.stock_code,
            stock_name=snapshot.stock_name,
            as_of_time=snapshot.as_of_time,
            short_score=short_score.quantize(Decimal("0.01")),
            long_score=long_score.quantize(Decimal("0.01")),
            data_completeness=Decimal("1"),
            evidence_ids=snapshot.evidence_ids,
        )

    def decide(self, candidate: StockCandidate, snapshot: MarketSnapshot) -> list[HorizonDecision]:
        short_action = Action.BUY if candidate.short_score >= 70 else Action.WATCH
        long_action = Action.BUY if candidate.long_score >= 65 else Action.AVOID
        short_weight = Decimal("0.10") if short_action is Action.BUY else Decimal("0")
        long_weight = Decimal("0.10") if long_action is Action.BUY else Decimal("0")
        return [
            HorizonDecision(
                stock_code=candidate.stock_code,
                as_of_time=candidate.as_of_time,
                evidence_ids=candidate.evidence_ids,
                horizon=Horizon.SHORT,
                action=short_action,
                confidence=min(Decimal("0.90"), candidate.short_score / 100),
                target_weight=short_weight,
                trigger_conditions=["趋势动量与量价评分达到确定性阈值"],
                invalidation_conditions=["收盘价跌破固定样例中的趋势失效阈值"],
                risk_warnings=["日线模型无法刻画盘中价格路径"],
            ),
            HorizonDecision(
                stock_code=candidate.stock_code,
                as_of_time=candidate.as_of_time,
                evidence_ids=candidate.evidence_ids,
                horizon=Horizon.LONG,
                action=long_action,
                confidence=min(Decimal("0.90"), candidate.long_score / 100),
                target_weight=long_weight,
                trigger_conditions=["质量、成长与估值平均分达到确定性阈值"],
                invalidation_conditions=["后续公开财务证据使长期评分跌破阈值"],
                risk_warnings=["Phase 1 使用伪造财务特征，不代表真实公司基本面"],
            ),
        ]

    def resolve(self, decisions: list[HorizonDecision]) -> ResolvedDecision:
        short = next(item for item in decisions if item.horizon is Horizon.SHORT)
        long = next(item for item in decisions if item.horizon is Horizon.LONG)
        opposed = (short.action in {Action.BUY, Action.PROBE} and long.action is Action.AVOID) or (
            long.action in {Action.BUY, Action.PROBE} and short.action is Action.EXIT
        )
        if opposed:
            final_action = Action.PROBE if short.action is Action.BUY else Action.WATCH
            conflict = ConflictLevel.HIGH
            short_weight = min(short.target_weight, Decimal("0.05"))
            long_weight = Decimal("0")
            blocking = ["短长周期结论冲突，禁止升级为完整仓位"]
        else:
            final_action = Action.BUY if Action.BUY in {short.action, long.action} else Action.WATCH
            conflict = ConflictLevel.NONE
            short_weight = short.target_weight
            long_weight = long.target_weight
            blocking = []
        total_weight = min(Decimal("0.20"), short_weight + long_weight)
        return ResolvedDecision(
            stock_code=short.stock_code,
            as_of_time=short.as_of_time,
            short_action=short.action,
            long_action=long.action,
            final_action=final_action,
            short_target_weight=short_weight,
            long_target_weight=long_weight,
            total_target_weight=total_weight,
            confidence=min(short.confidence, long.confidence),
            conflict_level=conflict,
            execution_allowed=total_weight > 0,
            blocking_reasons=blocking,
            trigger_conditions=short.trigger_conditions + long.trigger_conditions,
            invalidation_conditions=short.invalidation_conditions + long.invalidation_conditions,
            risk_warnings=short.risk_warnings + long.risk_warnings,
            evidence_ids=sorted(set(short.evidence_ids + long.evidence_ids)),
        )
