# ADR 0003: preserve cross-source conflicts

Status: accepted in Phase 2.

## Decision

Compare OHLCV fields with configurable absolute and relative tolerances. When a conflict exceeds both tolerances, preserve every source record, append a `DataQualityIssue`, and mark affected versions `CONFLICT`.

Never average, overwrite or silently select a winner. Default downstream eligibility rejects conflict and invalid states. Degraded mode requires an explicit configuration change and remains visible in diagnostics.

## Rationale

Automatic averaging destroys provenance and can manufacture a price that no source reported. Silent source priority hides exactly the data-quality failure that PIT research must expose.
