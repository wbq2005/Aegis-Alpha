from decimal import Decimal
from pathlib import Path

from apps.cli.demo import run_demo
from packages.agent_core.config import load_settings
from packages.portfolio_core.models import OrderStatus

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_demo_completes_next_open_paper_trade() -> None:
    settings = load_settings(PROJECT_ROOT / "configs" / "default.yaml")

    result = run_demo(PROJECT_ROOT, settings)

    assert result.order.status is OrderStatus.FILLED
    assert result.fill.execution_time > result.order.signal_time
    assert result.fill.quantity % 100 == 0
    assert result.account.available_cash >= Decimal("40000")
    assert result.report_path.exists()
    report = result.report_path.read_text(encoding="utf-8")
    assert "不构成投资建议" in report
    assert "EVD-DEMO-001" in report
