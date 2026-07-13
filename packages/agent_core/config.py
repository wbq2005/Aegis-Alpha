from __future__ import annotations

import logging
import os
from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from packages.portfolio_core.models import AllocationConstraints, FeeSchedule


class AppSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    environment: str
    log_level: str
    database_path: Path
    artifact_dir: Path


class DataSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    raw_path: Path
    normalized_path: Path
    pit_snapshot_path: Path
    cache_path: Path
    provider_priorities: list[str]
    timeout_seconds: float
    retry_count: int
    backoff_seconds: float
    rate_limit_per_second: float
    cache_ttl_seconds: int
    conflict_absolute_tolerance: Decimal
    conflict_relative_tolerance: Decimal
    degraded_mode: bool
    timezone: str


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    app: AppSettings
    portfolio: AllocationConstraints
    simulation: FeeSchedule
    data: DataSettings
    llm: dict[str, str]


def load_settings(path: Path) -> Settings:
    _load_env_file(path.parent.parent / ".env")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("configuration root must be a mapping")
    return Settings.model_validate(raw)


def _load_env_file(path: Path) -> None:
    """Load a minimal .env file without ever logging values."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", maxsplit=1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def decimal_text(value: Decimal) -> str:
    return format(value, "f")
