# Phase 2 data contracts

所有标准模型位于 `packages/data_core/models.py`，使用 Pydantic、显式枚举、带时区时间和 `Decimal`。Provider 返回 `ProviderEnvelope[T]`，统一包含：

- `data`
- `provider`
- `fetched_at`
- `as_of_time`
- `schema_version`
- `warnings`
- `quality_status`

## 时间语义

- `event_time`：事件发生时间。
- `published_time`：来源公开信息的时间。
- `fetched_time`：本系统抓取时间。
- `known_at`：该标准记录最早允许进入决策的时间。
- `as_of_time`：查询或运行的知识截止点。

任何 PIT 查询必须满足 `known_at <= as_of_time`。财报、公告、指数成分和归一化行情的新版本只追加，不覆盖旧版本。

## 主要模型

| Model | Business identity | Version/PIT notes |
|---|---|---|
| `TradingCalendarEntry` | market + trade_date | AKShare 只列开市日，不推断闭市行 |
| `IndexConstituentVersion` | index + stock + effective_from | effective interval 与 known_at 同时过滤 |
| `DailyBar` | stock + date + adjustment + source | 每个来源独立保存；冲突不合并 |
| `AdjustmentFactor` | stock + date + factor_type + source | factor 必须通过正值检查 |
| `FinancialStatementRecord` | stock + period + statement + metric + source | revision_no 和 known_at 决定可见版本 |
| `AnnouncementMetadata` | announcement_id + source | 修订通过新版本与 revision_of 表达 |
| `CorporateAction` | stock + action + announcement date + source | parameters 保留结构化事件参数 |
| `DataQualityIssue` | issue_id | 可重复运行、结构化详情、run_id |
| `SourceFetchRecord` | fetch content hash | 记录状态、重试、错误分类和 schema |

## 数值和单位

- 价格和金额使用 `Decimal`。
- `pct_change` 使用比例，例如 1% 保存为 `0.01`。
- AKShare `stock_zh_a_hist` 的成交量文档单位为“手”，adapter 统一乘以 100 保存为“股”，并在 envelope warning 中披露。
- 来源未提供的字段不得静默填充。可推导字段必须在 adapter 中显式实现并记录来源限制。

## Quality status

`GOOD / WARNING / INCOMPLETE / CONFLICT / INVALID`。默认下游门禁排除 `CONFLICT` 和 `INVALID`；只有显式启用 degraded mode 才允许冲突数据继续流转。
