from __future__ import annotations

import os
from pathlib import Path

import typer

from apps.cli.data import build_data_service, data_app
from apps.cli.demo import run_demo
from packages.agent_core.config import Settings, configure_logging, load_settings
from packages.data_core.database import initialize_duckdb

app = typer.Typer(help="AegisAlpha research and paper-trading CLI.", no_args_is_help=True)


def _discover_project_root() -> Path:
    configured = os.getenv("AEGIS_PROJECT_ROOT")
    candidates = [Path(configured)] if configured else []
    candidates.extend([Path.cwd(), Path(__file__).resolve().parents[2]])
    for candidate in candidates:
        if (candidate / "configs" / "default.yaml").exists():
            return candidate.resolve()
    raise FileNotFoundError(
        "AegisAlpha project root was not found; set AEGIS_PROJECT_ROOT to a directory "
        "containing configs/default.yaml"
    )


PROJECT_ROOT = _discover_project_root()
DEFAULT_CONFIG = PROJECT_ROOT / "configs" / "default.yaml"


def _settings() -> Settings:
    settings = load_settings(DEFAULT_CONFIG)
    configure_logging(settings.app.log_level)
    return settings


@app.callback()
def main(ctx: typer.Context) -> None:
    """Initialize shared configuration for CLI command groups."""
    settings = _settings()
    ctx.obj = build_data_service(PROJECT_ROOT, settings)


@app.command()
def doctor() -> None:
    """Validate configuration and initialize the local DuckDB metadata store."""
    settings = _settings()
    database_path = PROJECT_ROOT / settings.app.database_path
    initialize_duckdb(database_path)
    typer.echo(f"OK config={DEFAULT_CONFIG}")
    typer.echo(f"OK duckdb={database_path}")
    typer.echo("OK mode=paper-trading-only")


@app.command()
def demo() -> None:
    """Run the fixed, fictional, next-open paper-trading scenario."""
    settings = _settings()
    initialize_duckdb(PROJECT_ROOT / settings.app.database_path)
    result = run_demo(PROJECT_ROOT, settings)
    typer.echo(f"candidate={result.candidate.stock_code}")
    typer.echo(f"final_action={result.resolved.final_action.value}")
    typer.echo(f"order_status={result.order.status.value}")
    typer.echo(f"quantity={result.fill.quantity}")
    typer.echo(f"report={result.report_path}")


app.add_typer(data_app, name="data")


if __name__ == "__main__":
    app()
