# Point-in-Time Design

Each `Evidence` records:

- `event_time`: when the underlying event occurred;
- `published_time`: when the source published it;
- `fetched_time`: when AegisAlpha retrieved it;
- `known_at`: earliest time the system permits the evidence to influence a decision.

For an analysis cutoff `T`, an item is usable only when `known_at <= T`. A snapshot is usable only when its own `as_of_time <= T` and every referenced evidence item is usable. Backtests must query the same provider interface with a historical cutoff.

Financial statements require publication-time rather than reporting-period filtering. Corrections and restatements become new evidence with their own `known_at`; they do not rewrite what a historical run knew. Snapshots, code version, strategy version and configuration hashes will be frozen in `ExperimentRun`.

Paper signals are generated after the daily close. `earliest_execution_time` must be strictly later than `signal_time`; Phase 1 uses the next trading session's open. Same-day close fills are rejected by model validation and tests.
