from __future__ import annotations

import importlib
import importlib.util
from collections.abc import Callable
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Protocol, cast
from zoneinfo import ZoneInfo

from packages.data_core.models import (
    AdjustmentType,
    AnnouncementMetadata,
    DailyBar,
    IndexConstituentVersion,
    Market,
    ProviderEnvelope,
    ProviderHealth,
    ProviderHealthStatus,
    QualityStatus,
    StockMaster,
    TradingCalendarEntry,
)
from packages.data_core.providers.base import (
    ProviderRuntime,
    ProviderSchemaError,
    TabularFrame,
)
from packages.data_core.utils import content_hash

SHANGHAI = ZoneInfo("Asia/Shanghai")


class AKShareClient(Protocol):
    def tool_trade_date_hist_sina(self) -> TabularFrame: ...

    def index_stock_cons(self, symbol: str) -> TabularFrame: ...

    def stock_zh_a_hist(
        self,
        *,
        symbol: str,
        period: str,
        start_date: str,
        end_date: str,
        adjust: str,
        timeout: float,
    ) -> TabularFrame: ...

    def stock_info_a_code_name(self) -> TabularFrame: ...

    def stock_zh_a_disclosure_report_cninfo(
        self,
        *,
        symbol: str,
        market: str,
        keyword: str,
        category: str,
        start_date: str,
        end_date: str,
    ) -> TabularFrame: ...


def _default_client() -> AKShareClient:
    module = importlib.import_module("akshare")
    return cast(AKShareClient, module)


def normalize_stock_code(code: object) -> str:
    digits = str(code).strip().split(".")[0].zfill(6)
    if len(digits) != 6 or not digits.isdigit():
        raise ValueError(f"invalid A-share code: {code!r}")
    if digits.startswith(("4", "8", "92")):
        suffix = "BJ"
    elif digits.startswith(("5", "6", "9")):
        suffix = "SH"
    else:
        suffix = "SZ"
    return f"{digits}.{suffix}"


def _required_text(record: dict[str, object], key: str) -> str:
    value = record.get(key)
    if value is None or not str(value).strip():
        raise ValueError(f"{key} is empty")
    return str(value).strip()


def _required_decimal(record: dict[str, object], key: str) -> Decimal:
    value = record.get(key)
    if value is None or value == "":
        raise ValueError(f"{key} is empty")
    try:
        return Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"{key} is not numeric: {value!r}") from error


def _parse_date(value: object) -> date:
    text = str(value).strip().replace("/", "-")
    return date.fromisoformat(text)


class AKShareProvider:
    name = "akshare"
    schema_version = "akshare-1.18-v1"

    def __init__(
        self,
        runtime: ProviderRuntime,
        *,
        client_factory: Callable[[], AKShareClient] = _default_client,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.runtime = runtime
        self._client_factory = client_factory
        self._now = now or (lambda: datetime.now(UTC))

    def health(self) -> ProviderHealth:
        installed = importlib.util.find_spec("akshare") is not None
        return ProviderHealth(
            provider=self.name,
            status=(
                ProviderHealthStatus.AVAILABLE
                if installed
                else ProviderHealthStatus.UNAVAILABLE
            ),
            checked_at=self._now(),
            detail=(
                "adapter import is available; endpoint health is verified only by a fetch"
                if installed
                else "optional akshare dependency is not installed"
            ),
            capabilities=[
                "calendar",
                "csi300-current",
                "daily-bars",
                "stock-list",
                "cninfo-announcement-metadata",
            ],
        )

    def trading_calendar(
        self,
        *,
        as_of_time: datetime,
        offline: bool = False,
        force_refresh: bool = False,
    ) -> ProviderEnvelope[TradingCalendarEntry]:
        endpoint = "tool_trade_date_hist_sina"
        records, fetched_at, _ = self.runtime.fetch_records(
            endpoint=endpoint,
            dataset="calendar",
            parameters={},
            required_columns={"trade_date"},
            fetcher=lambda: self._client_factory().tool_trade_date_hist_sina(),
            schema_version=self.schema_version,
            validator=self._validate_calendar,
            offline=offline,
            force_refresh=force_refresh,
        )
        dates = sorted(_parse_date(record["trade_date"]) for record in records)
        data = [
            TradingCalendarEntry(
                trade_date=trade_date,
                market=Market.A_SHARE,
                is_open=True,
                previous_trade_date=dates[index - 1] if index > 0 else None,
                next_trade_date=dates[index + 1] if index + 1 < len(dates) else None,
                source=self.name,
                fetched_time=fetched_at,
                known_at=fetched_at,
            )
            for index, trade_date in enumerate(dates)
        ]
        return ProviderEnvelope[TradingCalendarEntry](
            data=data,
            provider=self.name,
            fetched_at=fetched_at,
            as_of_time=as_of_time,
            schema_version=self.schema_version,
            warnings=[
                "AKShare calendar endpoint lists open days only; closed-day rows are not inferred",
                "calendar known_at is conservatively set to fetch time",
            ],
            quality_status=QualityStatus.WARNING,
        )

    def current_csi300(
        self,
        *,
        as_of_time: datetime,
        offline: bool = False,
        force_refresh: bool = False,
    ) -> ProviderEnvelope[IndexConstituentVersion]:
        endpoint = "index_stock_cons"
        records, fetched_at, _ = self.runtime.fetch_records(
            endpoint=endpoint,
            dataset="csi300",
            parameters={"symbol": "000300"},
            required_columns={"品种代码", "品种名称", "纳入日期"},
            fetcher=lambda: self._client_factory().index_stock_cons(symbol="000300"),
            schema_version=self.schema_version,
            validator=self._validate_csi300,
            offline=offline,
            force_refresh=force_refresh,
        )
        data: list[IndexConstituentVersion] = []
        for record in records:
            stock_code = normalize_stock_code(record["品种代码"])
            source_record_id = content_hash(
                {
                    "index_code": "000300.SH",
                    "stock_code": stock_code,
                    "snapshot": fetched_at.date(),
                }
            )
            payload = {
                "index_code": "000300.SH",
                "stock_code": stock_code,
                "effective_from": fetched_at.date(),
                "source_record_id": source_record_id,
                "source": self.name,
            }
            data.append(
                IndexConstituentVersion(
                    index_code="000300.SH",
                    stock_code=stock_code,
                    effective_from=fetched_at.date(),
                    effective_to=None,
                    announced_at=None,
                    known_at=fetched_at,
                    source=self.name,
                    source_record_id=source_record_id,
                    content_hash=content_hash(payload),
                )
            )
        return ProviderEnvelope[IndexConstituentVersion](
            data=data,
            provider=self.name,
            fetched_at=fetched_at,
            as_of_time=as_of_time,
            schema_version=self.schema_version,
            warnings=[
                "only_current_snapshot: AKShare output is not treated as historical membership",
                "reported inclusion dates do not prove complete effective intervals",
            ],
            quality_status=QualityStatus.WARNING,
        )

    def daily_bars(
        self,
        stock_code: str,
        start_date: date,
        end_date: date,
        *,
        as_of_time: datetime,
        adjustment_type: AdjustmentType = AdjustmentType.NONE,
        offline: bool = False,
        force_refresh: bool = False,
    ) -> ProviderEnvelope[DailyBar]:
        endpoint = "stock_zh_a_hist"
        adjust = {
            AdjustmentType.NONE: "",
            AdjustmentType.FORWARD: "qfq",
            AdjustmentType.BACKWARD: "hfq",
        }[adjustment_type]
        bare_code = stock_code.split(".")[0]
        parameters = {
            "symbol": bare_code,
            "period": "daily",
            "start_date": start_date.strftime("%Y%m%d"),
            "end_date": end_date.strftime("%Y%m%d"),
            "adjust": adjust,
        }
        records, fetched_at, _ = self.runtime.fetch_records(
            endpoint=endpoint,
            dataset="daily-bars",
            parameters=parameters,
            required_columns={
                "日期",
                "股票代码",
                "开盘",
                "收盘",
                "最高",
                "最低",
                "成交量",
                "成交额",
                "涨跌幅",
            },
            fetcher=lambda: self._client_factory().stock_zh_a_hist(
                **parameters,
                timeout=self.runtime.timeout_seconds,
            ),
            schema_version=self.schema_version,
            validator=self._validate_daily_bars,
            offline=offline,
            force_refresh=force_refresh,
        )
        data = [
            self._map_daily_bar(record, fetched_at, adjustment_type) for record in records
        ]
        warnings = ["AKShare 成交量 is normalized from lots to shares"]
        quality = QualityStatus.GOOD
        if not data:
            warnings.append("provider returned no daily bars for the requested range")
            quality = QualityStatus.INCOMPLETE
        if adjustment_type is not AdjustmentType.NONE:
            warnings.append(
                "adjusted histories are snapshot-versioned and must not be assumed time invariant"
            )
            quality = QualityStatus.WARNING
        return ProviderEnvelope[DailyBar](
            data=data,
            provider=self.name,
            fetched_at=fetched_at,
            as_of_time=as_of_time,
            schema_version=self.schema_version,
            warnings=warnings,
            quality_status=quality,
        )

    def stock_list(
        self,
        *,
        as_of_time: datetime,
        offline: bool = False,
        force_refresh: bool = False,
    ) -> ProviderEnvelope[StockMaster]:
        endpoint = "stock_info_a_code_name"
        records, fetched_at, _ = self.runtime.fetch_records(
            endpoint=endpoint,
            dataset="stocks",
            parameters={},
            required_columns={"code", "name"},
            fetcher=lambda: self._client_factory().stock_info_a_code_name(),
            schema_version=self.schema_version,
            validator=self._validate_stock_list,
            offline=offline,
            force_refresh=force_refresh,
        )
        data = []
        for record in records:
            stock_code = normalize_stock_code(record["code"])
            suffix = stock_code.rsplit(".", maxsplit=1)[1]
            data.append(
                StockMaster(
                    stock_code=stock_code,
                    stock_name=_required_text(record, "name"),
                    market={"SH": Market.SSE, "SZ": Market.SZSE, "BJ": Market.BSE}[suffix],
                    source=self.name,
                    fetched_time=fetched_at,
                    known_at=fetched_at,
                )
            )
        return ProviderEnvelope[StockMaster](
            data=data,
            provider=self.name,
            fetched_at=fetched_at,
            as_of_time=as_of_time,
            schema_version=self.schema_version,
        )

    def announcements(
        self,
        stock_code: str,
        start_date: date,
        end_date: date,
        *,
        as_of_time: datetime,
        category: str = "",
        offline: bool = False,
        force_refresh: bool = False,
    ) -> ProviderEnvelope[AnnouncementMetadata]:
        endpoint = "stock_zh_a_disclosure_report_cninfo"
        bare_code = stock_code.split(".")[0]
        parameters = {
            "symbol": bare_code,
            "market": "沪深京",
            "keyword": "",
            "category": category,
            "start_date": start_date.strftime("%Y%m%d"),
            "end_date": end_date.strftime("%Y%m%d"),
        }
        records, fetched_at, _ = self.runtime.fetch_records(
            endpoint=endpoint,
            dataset="announcements",
            parameters=parameters,
            required_columns={"代码", "简称", "公告标题", "公告时间", "公告链接"},
            fetcher=lambda: self._client_factory().stock_zh_a_disclosure_report_cninfo(
                symbol=bare_code,
                market="沪深京",
                keyword="",
                category=category,
                start_date=parameters["start_date"],
                end_date=parameters["end_date"],
            ),
            schema_version=self.schema_version,
            validator=self._validate_announcements,
            offline=offline,
            force_refresh=force_refresh,
        )
        data: list[AnnouncementMetadata] = []
        for record in records:
            published_date = _parse_date(record["公告时间"])
            published_time = datetime.combine(published_date, time.min, SHANGHAI)
            title = _required_text(record, "公告标题")
            official_url = _required_text(record, "公告链接")
            record_hash = content_hash(
                {"title": title, "published_time": published_time, "url": official_url}
            )
            data.append(
                AnnouncementMetadata(
                    announcement_id=content_hash({"official_url": official_url}),
                    stock_code=normalize_stock_code(record["代码"]),
                    title=title,
                    category=category or "unspecified",
                    published_time=published_time,
                    known_at=max(fetched_at, published_time),
                    official_url=official_url,
                    source="cninfo-via-akshare",
                    content_hash=record_hash,
                )
            )
        return ProviderEnvelope[AnnouncementMetadata](
            data=data,
            provider=self.name,
            fetched_at=fetched_at,
            as_of_time=as_of_time,
            schema_version=self.schema_version,
            warnings=[
                "metadata only: announcement bodies are not redistributed",
                "announcement time has date precision; known_at is conservatively fetch time",
                "official links point to CNInfo and need review before public deployment",
            ],
            quality_status=QualityStatus.WARNING,
        )

    @staticmethod
    def _map_daily_bar(
        record: dict[str, object], fetched_at: datetime, adjustment_type: AdjustmentType
    ) -> DailyBar:
        trade_date = _parse_date(record["日期"])
        close = _required_decimal(record, "收盘")
        pct_change_percent = _required_decimal(record, "涨跌幅")
        pct_change = pct_change_percent / Decimal("100")
        denominator = Decimal("1") + pct_change
        pre_close = close / denominator if denominator != 0 else None
        known_at = datetime.combine(trade_date, time(15, 30), SHANGHAI)
        return DailyBar(
            stock_code=normalize_stock_code(record["股票代码"]),
            trade_date=trade_date,
            open=_required_decimal(record, "开盘"),
            high=_required_decimal(record, "最高"),
            low=_required_decimal(record, "最低"),
            close=close,
            volume=_required_decimal(record, "成交量") * Decimal(100),
            amount=_required_decimal(record, "成交额"),
            pre_close=pre_close,
            pct_change=pct_change,
            adjustment_type=adjustment_type,
            source="akshare",
            fetched_time=fetched_at,
            known_at=known_at,
        )

    @staticmethod
    def _validate_calendar(records: list[dict[str, object]]) -> None:
        for record in records:
            _parse_date(record["trade_date"])

    @staticmethod
    def _validate_csi300(records: list[dict[str, object]]) -> None:
        if not records:
            raise ProviderSchemaError("current CSI 300 response is empty")
        for record in records:
            normalize_stock_code(record["品种代码"])
            _required_text(record, "品种名称")
            _parse_date(record["纳入日期"])

    @staticmethod
    def _validate_daily_bars(records: list[dict[str, object]]) -> None:
        for record in records:
            AKShareProvider._map_daily_bar(record, datetime.now(UTC), AdjustmentType.NONE)

    @staticmethod
    def _validate_stock_list(records: list[dict[str, object]]) -> None:
        if not records:
            raise ProviderSchemaError("stock list response is empty")
        for record in records:
            normalize_stock_code(record["code"])
            _required_text(record, "name")

    @staticmethod
    def _validate_announcements(records: list[dict[str, object]]) -> None:
        for record in records:
            normalize_stock_code(record["代码"])
            _required_text(record, "公告标题")
            _parse_date(record["公告时间"])
            url = _required_text(record, "公告链接")
            if not url.startswith(("http://", "https://")):
                raise ValueError("公告链接 must be an absolute HTTP(S) URL")
