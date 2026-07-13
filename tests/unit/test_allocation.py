from datetime import datetime
from decimal import Decimal

from packages.portfolio_core.account import PaperAccount
from packages.portfolio_core.models import AllocationConstraints, Position
from packages.portfolio_core.services import GreedyPortfolioAllocator
from packages.quant_core.models import Action, ConflictLevel, ResolvedDecision

SIGNAL = datetime.fromisoformat("2026-07-10T15:30:00+08:00")
NEXT_OPEN = datetime.fromisoformat("2026-07-13T09:30:00+08:00")


def resolved(weight: Decimal = Decimal("0.20")) -> ResolvedDecision:
    return ResolvedDecision(
        stock_code="600000.SH",
        as_of_time=SIGNAL,
        short_action=Action.BUY,
        long_action=Action.BUY,
        final_action=Action.BUY,
        short_target_weight=Decimal("0.10"),
        long_target_weight=Decimal("0.10"),
        total_target_weight=weight,
        confidence=Decimal("0.70"),
        conflict_level=ConflictLevel.NONE,
        execution_allowed=True,
        blocking_reasons=[],
        trigger_conditions=["test trigger"],
        invalidation_conditions=["test invalidation"],
        risk_warnings=["test risk"],
        evidence_ids=["EVD-1"],
    )


def test_allocation_uses_board_lots_and_single_stock_cap() -> None:
    account = PaperAccount.open(Decimal("50000"))
    allocator = GreedyPortfolioAllocator(AllocationConstraints())

    order = allocator.allocate(resolved(), account, Decimal("20"), NEXT_OPEN)

    assert order is not None
    assert order.target_quantity % 100 == 0
    assert order.target_amount <= account.total_equity * Decimal("0.20")


def test_allocation_preserves_cash_buffer() -> None:
    account = PaperAccount.open(Decimal("50000"))
    allocator = GreedyPortfolioAllocator(AllocationConstraints(minimum_cash_ratio=Decimal("0.80")))

    order = allocator.allocate(resolved(), account, Decimal("20"), NEXT_OPEN)

    assert order is not None
    remaining_before_fees = account.available_cash - order.target_amount
    assert remaining_before_fees >= account.total_equity * Decimal("0.80")


def test_short_only_allocation_respects_ten_percent_cap() -> None:
    decision = resolved()
    decision = decision.model_copy(
        update={"long_action": Action.AVOID, "long_target_weight": Decimal("0")}
    )
    account = PaperAccount.open(Decimal("50000"))
    allocator = GreedyPortfolioAllocator(AllocationConstraints())

    order = allocator.allocate(decision, account, Decimal("20"), NEXT_OPEN)

    assert order is not None
    assert order.target_weight <= Decimal("0.10")


def test_existing_position_at_cap_does_not_receive_more_shares() -> None:
    account = PaperAccount.open(Decimal("40000"))
    account.positions["600000.SH"] = Position(
        stock_code="600000.SH",
        total_quantity=500,
        available_quantity=500,
        average_cost=Decimal("20"),
        market_value=Decimal("10000"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        short_term_quantity=0,
        long_term_quantity=500,
        opened_at=SIGNAL,
        last_updated_at=SIGNAL,
    )
    allocator = GreedyPortfolioAllocator(AllocationConstraints())

    order = allocator.allocate(resolved(), account, Decimal("20"), NEXT_OPEN)

    assert account.total_equity == Decimal("50000")
    assert order is None
