# Phase 2 validation report

Validation date: 2026-07-14 (Asia/Shanghai).

## Baseline

Before Phase 2 changes: 11 tests passed; Ruff and strict Mypy passed.

## Offline result

- `uv sync --extra dev --extra api`: passed.
- `uv run pytest`: 29 passed, 1 network test deselected.
- `uv run ruff check .`: passed.
- `uv run mypy packages apps`: passed.
- Combined package/application coverage: 78%.

The added offline cases cover provider mapping, schema failure, tokenless Tushare, raw immutability, normalized/PIT versions, financial and announcement revisions, effective index membership, duplicate/invalid bars, conflict preservation and strategy blocking, JSON CLI output, secret redaction, cache hits, retry bounds and non-trading-day warnings.

## Network result

- Installed the optional `data` extra with AKShare 1.18.64 and Tushare 1.4.29.
- Explicit opt-in run: `1 passed in 18.47s`.
- The live AKShare stock-list response passed the current schema and type mapping.
- A persisted CLI update fetched one `600000.SH` daily bar for 2026-07-10 with `quality_status=GOOD` and zero quality issues.
- A PIT query at `2026-07-10T15:30:00+08:00` returned that row with `future_rows_returned=0`.
- `aegis data doctor --json` reported schema version 2, AKShare available, one daily-bar row, missing rate 0.0 and no conflicts.

A future network failure remains a provider observation, not a reason to fabricate rows or weaken schema validation.

## Docker result

- Built the multi-stage test image from `python:3.13-slim`.
- Linux container run: Python 3.13.14; 29 tests passed and 1 network test was deselected.
- Rebuilt and started the Compose API service; Docker reported it as healthy.
- `GET /health` returned HTTP 200 with `{"status":"ok","trading_mode":"paper-only"}`.
- `aegis data doctor --json` ran successfully inside the runtime container and reported schema version 2 with a healthy PIT query.
- The container intentionally had no persisted market rows before a provider update; empty coverage was reported rather than populated with fixtures.

## Known operational boundary

On Windows, independent CLI processes must not initialize or write the same DuckDB file concurrently. Parallel acceptance commands reproduced DuckDB's explicit file-lock error; the same commands all passed when run sequentially. Long-running or multi-user deployment therefore requires a single writer/worker boundary, which remains a later web-service concern rather than being hidden by retries.

## Claims not made

- No claim of complete or trade-grade data.
- No claim of historical CSI 300 constituent coverage.
- No real orders, broker integration, web frontend or LLM investment decisions.
- No strategy profitability claim.
