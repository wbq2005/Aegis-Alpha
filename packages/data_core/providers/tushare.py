from __future__ import annotations

import importlib
import importlib.util
import os
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Protocol, cast

from packages.data_core.models import (
    Market,
    ProviderEnvelope,
    ProviderHealth,
    ProviderHealthStatus,
    QualityStatus,
    TradingCalendarEntry,
)
from packages.data_core.providers.base import (
    ProviderRuntime,
    ProviderUnavailableError,
    TabularFrame,
)


class TushareClient(Protocol):
    def trade_cal(
        self, *, exchange: str, start_date: str, end_date: str
    ) -> TabularFrame: ...


class TushareModule(Protocol):
    def pro_api(self, token: str) -> TushareClient: ...


def _default_client(token: str) -> TushareClient:
    module = cast(TushareModule, importlib.import_module("tushare"))
    return module.pro_api(token)


def _parse_compact_date(value: object) -> date:
    text = str(value).strip().replace("-", "")
    if len(text) != 8 or not text.isdigit():
        raise ValueError(f"invalid compact date: {value!r}")
    return datetime.strptime(text, "%Y%m%d").date()


class TushareProvider:
    name = "tushare"
    schema_version = "tushare-trade-cal-v1"

    def __init__(
        self,
        runtime: ProviderRuntime,
        *,
        token: str | None = None,
        client_factory: Callable[[str], TushareClient] = _default_client,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.runtime = runtime
        self._token = token if token is not None else os.getenv("TUSHARE_TOKEN")
        self._client_factory = client_factory
        self._now = now or (lambda: datetime.now(UTC))

    def health(self) -> ProviderHealth:
        installed = importlib.util.find_spec("tushare") is not None
        if not self._token:
            status = ProviderHealthStatus.UNAVAILABLE
            detail = "TUSHARE_TOKEN is not configured"
        elif not installed:
            status = ProviderHealthStatus.UNAVAILABLE
            detail = "optional tushare dependency is not installed"
        else:
            status = ProviderHealthStatus.AVAILABLE
            detail = "token and adapter import are present; account permission is checked on fetch"
        return ProviderHealth(
            provider=self.name,
            status=status,
            checked_at=self._now(),
            detail=detail,
            capabilities=["calendar"],
        )

    def trading_calendar(
        self,
        start_date: date,
        end_date: date,
        *,
        as_of_time: datetime,
        offline: bool = False,
        force_refresh: bool = False,
    ) -> ProviderEnvelope[TradingCalendarEntry]:
        if not self._token:
            raise ProviderUnavailableError(
                "Tushare is unavailable: TUSHARE_TOKEN is not configured"
            )
        token = self._token
        parameters = {
            "exchange": "SSE",
            "start_date": start_date.strftime("%Y%m%d"),
            "end_date": end_date.strftime("%Y%m%d"),
        }
        records, fetched_at, _ = self.runtime.fetch_records(
            endpoint="trade_cal",
            dataset="calendar",
            parameters=parameters,
            required_columns={"exchange", "cal_date", "is_open", "pretrade_date"},
            fetcher=lambda: self._client_factory(token).trade_cal(
                exchange="SSE",
                start_date=parameters["start_date"],
                end_date=parameters["end_date"],
            ),
            schema_version=self.schema_version,
            validator=self._validate_calendar,
            offline=offline,
            force_refresh=force_refresh,
            secrets=[token],
        )
        sorted_records = sorted(records, key=lambda item: _parse_compact_date(item["cal_date"]))
        open_dates = [
            _parse_compact_date(record["cal_date"])
            for record in sorted_records
            if str(record["is_open"]) == "1"
        ]
        data: list[TradingCalendarEntry] = []
        for record in sorted_records:
            trade_date = _parse_compact_date(record["cal_date"])
            previous_raw = record.get("pretrade_date")
            previous = (
                _parse_compact_date(previous_raw)
                if previous_raw is not None and str(previous_raw).strip()
                else None
            )
            next_open = next((item for item in open_dates if item > trade_date), None)
            data.append(
                TradingCalendarEntry(
                    trade_date=trade_date,
                    market=Market.SSE,
                    is_open=str(record["is_open"]) == "1",
                    previous_trade_date=previous,
                    next_trade_date=next_open,
                    source=self.name,
                    fetched_time=fetched_at,
                    known_at=fetched_at,
                )
            )
        return ProviderEnvelope[TradingCalendarEntry](
            data=data,
            provider=self.name,
            fetched_at=fetched_at,
            as_of_time=as_of_time,
            schema_version=self.schema_version,
            warnings=[
                "Tushare access depends on account permissions and points",
                "calendar known_at is conservatively set to fetch time",
            ],
            quality_status=QualityStatus.WARNING,
        )

    @staticmethod
    def _validate_calendar(records: list[dict[str, object]]) -> None:
        for record in records:
            _parse_compact_date(record["cal_date"])
            if str(record["is_open"]) not in {"0", "1"}:
                raise ValueError("is_open must be 0 or 1")
