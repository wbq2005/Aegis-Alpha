# ADR 0002: raw, normalized and PIT storage

Status: accepted in Phase 2.

## Decision

Use immutable JSON raw snapshots, DuckDB normalized version tables, Parquet batches for large normalized data, and repository-filtered PIT snapshots.

## Rationale

Raw evidence must survive mapping changes. DuckDB keeps the local MVP simple and queryable. Parquet provides portable columnar batches without turning PostgreSQL into a market-data store. PIT is a query rule (`known_at <= as_of_time`) plus optional materialization, not a mutable “latest” table.

## Consequences

Storage is append-oriented and consumes more disk. Version compaction, retention and object storage are deferred. CLI and strategy code may not bypass repositories with ad hoc SQL.
