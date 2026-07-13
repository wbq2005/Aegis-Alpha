# Point-in-time examples

## Daily bars

```powershell
aegis data pit-query --dataset daily-bars --symbol 600000.SH `
  --as-of 2025-06-30T15:30:00+08:00 --json
```

Repository 查询条件固定包含：

```sql
known_at <= as_of_time
```

随后对同一业务键和来源选择截止点前的最后版本。CLI 额外验证所有返回行都满足条件，并输出 `future_rows_returned: 0`。

## Financial revision

- 2025-03-28 已知 revision 0。
- 2025-04-10 发布 revision 1。
- `as_of=2025-04-01` 必须返回 revision 0。
- `as_of=2025-04-11` 才能返回 revision 1。

旧版本保留在 DuckDB 中，不使用 `UPDATE` 覆盖。

## Current CSI 300 snapshot

2026-07-14 抓到的 current constituent snapshot，其 `known_at` 为抓取时间，`effective_from` 为快照日期。系统不会让 2025 年的 PIT 查询看到该快照，也不会使用接口中的单个“纳入日期”重建整套历史成分。
