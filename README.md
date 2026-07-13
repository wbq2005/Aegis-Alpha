# AegisAlpha（阿尔法盾）

Evidence-grounded, point-in-time, dual-horizon A-share research and paper-trading infrastructure.

AegisAlpha 面向约 5 万元个人资金账户。Phase 2 已完成真实 A 股数据基础设施：外部数据先进入不可变 raw 快照，再映射到统一模型并保存到 DuckDB/Parquet，所有历史查询统一执行 `known_at <= as_of_time`。系统仍不连接券商、不执行真实交易，也不构成投资建议。

## Phase 2 能力

- 严格的数据契约：交易日历、指数成分、日线、复权因子、财务记录、公告元数据、公司行动、质量问题和抓取审计。
- AKShare 适配：A 股开市日、沪深 300 当前快照、历史日线、股票列表、巨潮公告元数据。
- 可选 Tushare 适配：交易日历；token 缺失或权限不足时显式降级。
- 三层存储：`raw`、`normalized`、`pit_snapshot`。
- schema 迁移、缓存、请求指纹、有界重试、超时、限流和脱敏审计。
- 跨源字段级核对；冲突保留双方记录且禁止自动平均。
- 默认完全离线测试；network tests 必须显式授权。
- `aegis data update|doctor|coverage|show|pit-query`，支持人类可读输出和 JSON。

## 安装与验证

```powershell
uv sync --extra dev --extra api
uv run pytest
uv run ruff check .
uv run mypy packages apps
uv run aegis doctor
uv run aegis demo
uv run aegis data doctor --json
```

真实 provider 是可选依赖：

```powershell
uv sync --extra dev --extra api --extra data
uv run aegis data update --dataset daily-bars --provider akshare `
  --symbols 600000.SH --start-date 2025-06-01 --end-date 2025-06-30
```

Tushare token 只允许放入环境变量或未提交的 `.env`：

```powershell
$env:TUSHARE_TOKEN = "..."
```

Docker 可用于运行跨平台测试和本地 API：

```powershell
docker build --target test -t aegis-alpha-test -f docker/Dockerfile .
docker run --rm aegis-alpha-test
docker compose up -d --build api
Invoke-RestMethod http://127.0.0.1:8000/health
docker compose exec -T api aegis data doctor --json
docker compose down
```

## 数据 CLI

```powershell
aegis data update --dataset calendar --provider auto
aegis data update --dataset csi300 --provider akshare
aegis data update --dataset announcements --provider akshare --symbols 600000.SH
aegis data coverage --json
aegis data show --dataset daily-bars --limit 5 --json
aegis data pit-query --dataset daily-bars --symbol 600000.SH `
  --as-of 2025-06-30T15:30:00+08:00 --json
```

`all` 会更新日历、沪深 300 当前快照、股票列表，并在提供 `--symbols` 时更新日线与公告。AKShare 当前成分绝不会被冒充为历史成分。

## 重要限制

- AKShare 是研究原型适配器，不等于拥有其上游数据的公开再分发许可。
- Tushare 可用接口取决于账户 token、积分和权限。
- 巨潮公告目前只保存必要元数据、哈希和官方链接，不再分发正文。
- 当前没有可靠的沪深 300 历史成分源，因此只支持当前快照。
- 日线、日历和公告仍可能存在源站错误、延迟和字段变化；真实投资前需要更高质量数据源和人工核验。

设计细节见 [data contracts](docs/data_contracts.md)、[storage design](docs/storage_design.md)、[PIT examples](docs/pit_examples.md) 和 [Phase 2 validation](docs/phase2_validation_report.md)。

## 开发说明

本项目使用 OpenAI Codex 辅助需求拆解、代码实现、测试与文档编写；所有生成内容仍需由维护者审查，金融数据结论也必须经过独立核验。
