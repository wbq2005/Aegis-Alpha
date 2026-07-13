from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from packages.agent_core.config import Settings
from packages.agent_core.llm import MockLLMProvider
from packages.agent_core.orchestrator import ResearchOrchestrator
from packages.data_core.models import MarketSnapshot
from packages.data_core.provider import MockDataProvider
from packages.portfolio_core.account import PaperAccount
from packages.portfolio_core.models import FillResult, PaperOrder
from packages.portfolio_core.services import GreedyPortfolioAllocator, NextOpenFillModel
from packages.quant_core.models import HorizonDecision, ResolvedDecision, StockCandidate
from packages.quant_core.rules import DeterministicRuleEngine


@dataclass(frozen=True)
class DemoResult:
    candidate: StockCandidate
    decisions: list[HorizonDecision]
    resolved: ResolvedDecision
    order: PaperOrder
    fill: FillResult
    account: PaperAccount
    report_path: Path


def run_demo(project_root: Path, settings: Settings) -> DemoResult:
    fixture_path = project_root / "demo_fixtures" / "market_scenario.json"
    provider = MockDataProvider(fixture_path)
    as_of_time = datetime.fromisoformat("2026-07-10T15:30:00+08:00")
    snapshots = provider.snapshots_as_of(as_of_time)
    if not snapshots:
        raise RuntimeError("demo fixture produced no point-in-time snapshots")
    snapshot: MarketSnapshot = snapshots[0]
    engine = DeterministicRuleEngine()
    candidate = engine.candidate(snapshot)
    decisions = engine.decide(candidate, snapshot)
    resolved = engine.resolve(decisions)

    account = PaperAccount.open(settings.portfolio.initial_capital)
    allocator = GreedyPortfolioAllocator(settings.portfolio, settings.simulation)
    order = allocator.allocate(
        resolved,
        account,
        snapshot.close,
        snapshot.next_trading_day,
    )
    if order is None:
        raise RuntimeError("demo allocation unexpectedly produced no order")

    broker = NextOpenFillModel(settings.simulation)
    broker.submit(order)
    account.pending_orders.append(order)
    fill = broker.fill_at_next_open(order, snapshot.next_open, snapshot.next_trading_day)
    account.apply_buy_fill(order, fill)
    account.pending_orders.remove(order)
    account.completed_orders.append(order)

    narrative = ResearchOrchestrator(MockLLMProvider()).explain(resolved)
    report_path = project_root / settings.app.artifact_dir / "demo-report.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        _render_report(candidate, resolved, order, fill, account, narrative),
        encoding="utf-8",
    )
    return DemoResult(candidate, decisions, resolved, order, fill, account, report_path)


def _render_report(
    candidate: StockCandidate,
    resolved: ResolvedDecision,
    order: PaperOrder,
    fill: FillResult,
    account: PaperAccount,
    narrative: str,
) -> str:
    evidence = ", ".join(resolved.evidence_ids)
    triggers = "\n".join(f"- {item}" for item in resolved.trigger_conditions)
    invalidations = "\n".join(f"- {item}" for item in resolved.invalidation_conditions)
    risks = "\n".join(f"- {item}" for item in resolved.risk_warnings)
    return f"""# AegisAlpha Phase 1 Demo Report

> 仅用于工程验证与模拟交易，不构成投资建议，不承诺收益。所有样例数据均为伪造。

## 研究快照

| 字段 | 结果 |
|---|---|
| 股票 | {candidate.stock_code} {candidate.stock_name} |
| as_of_time | {candidate.as_of_time.isoformat()} |
| 短线动作 | {resolved.short_action.value} |
| 长线动作 | {resolved.long_action.value} |
| 最终动作 | {resolved.final_action.value} |
| confidence | {resolved.confidence} |
| evidence_ids | {evidence} |

## 执行结果

| 字段 | 结果 |
|---|---|
| 订单状态 | {order.status.value} |
| 信号时间 | {order.signal_time.isoformat()} |
| 最早成交时间 | {order.earliest_execution_time.isoformat()} |
| 数量 | {fill.quantity} 股 |
| 次日开盘模拟成交价（含滑点） | {fill.price} |
| 费用 | {fill.fees} |
| 剩余现金 | {account.available_cash.quantize(Decimal("0.01"))} |

## 触发条件

{triggers}

## 失效条件

{invalidations}

## 风险提示

{risks}

## 文字解释层

{narrative}
"""
