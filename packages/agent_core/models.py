from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class ThesisStatus(StrEnum):
    ACTIVE = "active"
    WEAKENED = "weakened"
    CONTRADICTED = "contradicted"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"


class ThesisMemory(BaseModel):
    model_config = ConfigDict(frozen=True)

    thesis_id: str
    stock_code: str
    horizon: str
    claim: str
    evidence_ids: list[str] = Field(min_length=1)
    created_at: AwareDatetime
    last_confirmed_at: AwareDatetime
    expires_at: datetime | None = None
    confidence: float = Field(ge=0, le=1)
    status: ThesisStatus
    superseded_by: str | None = None


class ExperimentRun(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: str
    created_at: AwareDatetime
    git_commit: str
    strategy_version: str
    prompt_version: str
    model_provider: str
    model_name: str
    model_parameters: dict[str, Any]
    data_snapshot_id: str
    as_of_time: AwareDatetime
    portfolio_config_hash: str
    fee_config_hash: str
    random_seed: int | None = None
