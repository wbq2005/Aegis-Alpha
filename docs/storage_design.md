# Raw, normalized and PIT storage

## Raw

路径：`data/raw/{provider}/{dataset}/{fetch_date}/{request_hash_prefix}/{content_hash_prefix}.json`

raw 快照不可变。相同请求和相同内容复用同一文件；相同请求的新内容形成新的内容哈希文件，旧文件不被覆盖。Windows 路径只使用哈希前缀，DuckDB 的 `raw_snapshot_metadata` 始终保存完整请求哈希、完整内容哈希、相对路径、抓取时间和行数。

## Normalized

DuckDB 保存可查询的版本元数据和标准 JSON payload。业务键不含 `known_at`，版本键包含完整 payload 哈希，因此不同 `known_at`、修订号或质量状态会追加新版本。

大表批次同时写入：

`data/normalized/{dataset}/source={provider}/fetch_date={date}/{content_hash}.parquet`

CLI、策略和 Agent 不直接写 SQL；它们只能使用 repository。

## PIT snapshot

Repository 先执行 `known_at <= as_of_time`，再按业务键和来源选截止点前最新版。`pit-query` 可将过滤后的结果不可变物化到：

`data/pit_snapshot/{dataset}/as_of_date={date}/{content_hash}.json`

物化文件是审计产物，不取代 DuckDB repository 的统一过滤规则。

## Migrations

`initialize_duckdb()` 自动创建 `schema_migrations` 并按版本执行事务化 migration。Phase 0/1 是 version 1；Phase 2 数据表是 version 2。初始化不依赖手工 SQL。
