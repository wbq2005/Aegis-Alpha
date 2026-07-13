from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any, cast

import typer

from packages.agent_core.config import Settings
from packages.data_core.service import (
    DataInfrastructureConfig,
    DataService,
    DatasetName,
    ProviderName,
)

data_app = typer.Typer(help="Point-in-time market data management.", no_args_is_help=True)


def build_data_service(project_root: Path, settings: Settings) -> DataService:
    data = settings.data
    return DataService(
        DataInfrastructureConfig(
            database_path=project_root / settings.app.database_path,
            raw_path=project_root / data.raw_path,
            normalized_path=project_root / data.normalized_path,
            pit_snapshot_path=project_root / data.pit_snapshot_path,
            cache_path=project_root / data.cache_path,
            provider_priorities=tuple(data.provider_priorities),
            timeout_seconds=data.timeout_seconds,
            retry_count=data.retry_count,
            backoff_seconds=data.backoff_seconds,
            rate_limit_per_second=data.rate_limit_per_second,
            cache_ttl_seconds=data.cache_ttl_seconds,
            conflict_absolute_tolerance=data.conflict_absolute_tolerance,
            conflict_relative_tolerance=data.conflict_relative_tolerance,
            degraded_mode=data.degraded_mode,
        )
    )


def _emit(payload: Any, *, json_output: bool) -> None:
    if json_output:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=str, sort_keys=True))
        return
    if isinstance(payload, list):
        for item in payload:
            _emit(item, json_output=False)
        return
    if isinstance(payload, dict):
        typer.echo(" ".join(f"{key}={value}" for key, value in payload.items()))
        return
    typer.echo(str(payload))


def _parse_symbols(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip().upper() for item in raw.split(",") if item.strip()]


def _aware_datetime(raw: str) -> datetime:
    value = datetime.fromisoformat(raw)
    if value.tzinfo is None or value.utcoffset() is None:
        raise typer.BadParameter("--as-of must include an explicit UTC offset")
    return value


def _date_value(raw: str | None, option_name: str) -> date | None:
    if raw is None:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as error:
        raise typer.BadParameter(f"{option_name} must use YYYY-MM-DD") from error


@data_app.command("update")
def update_data(
    ctx: typer.Context,
    dataset: str = typer.Option(
        "all", help="calendar|csi300|daily-bars|announcements|all"
    ),
    provider: str = typer.Option("auto", help="akshare|tushare|auto"),
    start_date: Annotated[str | None, typer.Option()] = None,
    end_date: Annotated[str | None, typer.Option()] = None,
    symbols: str | None = typer.Option(None, help="Comma-separated normalized stock codes."),
    offline: bool = typer.Option(False, help="Use cache only; never call a provider."),
    force_refresh: bool = typer.Option(False, help="Ignore cache and fetch a new raw snapshot."),
    json_output: bool = typer.Option(False, "--json", help="Emit stable JSON."),
) -> None:
    if dataset not in {"calendar", "csi300", "daily-bars", "announcements", "all"}:
        raise typer.BadParameter("unsupported dataset")
    if provider not in {"akshare", "tushare", "auto"}:
        raise typer.BadParameter("unsupported provider")
    service = cast(DataService, ctx.obj)
    results = service.update(
        dataset=cast(DatasetName, dataset),
        provider=cast(ProviderName, provider),
        start_date=_date_value(start_date, "--start-date"),
        end_date=_date_value(end_date, "--end-date"),
        symbols=_parse_symbols(symbols),
        offline=offline,
        force_refresh=force_refresh,
    )
    _emit([item.model_dump(mode="json") for item in results], json_output=json_output)


@data_app.command("doctor")
def data_doctor(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json", help="Emit stable JSON."),
) -> None:
    service = cast(DataService, ctx.obj)
    _emit(service.doctor(), json_output=json_output)


@data_app.command("coverage")
def data_coverage(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json", help="Emit stable JSON."),
) -> None:
    service = cast(DataService, ctx.obj)
    _emit(service.catalog_repository.coverage(), json_output=json_output)


@data_app.command("show")
def data_show(
    ctx: typer.Context,
    dataset: str = typer.Option(..., help="Dataset to inspect."),
    limit: int = typer.Option(10, min=1, max=100),
    json_output: bool = typer.Option(False, "--json", help="Emit stable JSON."),
) -> None:
    service = cast(DataService, ctx.obj)
    _emit(service.catalog_repository.show(dataset, limit), json_output=json_output)


@data_app.command("pit-query")
def pit_query(
    ctx: typer.Context,
    dataset: str = typer.Option(..., help="Currently supported: daily-bars."),
    symbol: str = typer.Option(..., help="Normalized stock code, e.g. 600000.SH."),
    as_of: str = typer.Option(..., help="ISO-8601 timestamp with UTC offset."),
    json_output: bool = typer.Option(False, "--json", help="Emit stable JSON."),
) -> None:
    if dataset != "daily-bars":
        raise typer.BadParameter("PIT query currently supports daily-bars only")
    service = cast(DataService, ctx.obj)
    cutoff = _aware_datetime(as_of)
    records = service.pit_query_daily_bars(symbol.upper(), cutoff)
    payload = {
        "dataset": dataset,
        "symbol": symbol.upper(),
        "as_of_time": cutoff.isoformat(),
        "rows": [item.model_dump(mode="json") for item in records],
        "future_rows_returned": 0,
    }
    _emit(payload, json_output=json_output)
