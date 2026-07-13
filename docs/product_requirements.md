# Product Requirements — Phase 0/1

## Product statement

AegisAlpha is a research and paper-trading assistant for an approximately CNY 50,000 A-share account. It produces separate short-horizon (3–15 trading days) and long-horizon (3–12 months) decisions and turns deterministic decisions into capital-aware paper orders.

## Phase 1 users and jobs

- A developer can validate architecture with a fixed fictional scenario.
- A researcher can inspect every input time, evidence identifier, rule decision and paper fill.
- A future non-technical user can access the same core through API/Web adapters without duplicating financial logic.

## Required outputs

Every decision carries `as_of_time`, `evidence_ids`, `confidence`, `trigger_conditions`, `invalidation_conditions`, and `risk_warnings`. The demo emits a Markdown report and a paper-account state transition.

## Account defaults

- Initial capital: CNY 50,000.
- Maximum positions: 6 total, 5 long horizon, 3 short horizon.
- Maximum one-stock exposure: 20%; short-only exposure: 10%.
- Minimum cash buffer: 20%.
- Board lot: 100 shares.

## Explicit non-goals

No live data, intraday signals, web UI, brokerage connectivity, automated trading, profit claims, model-trained forecasts, production authentication, or public data redistribution is included in Phase 1.

## Acceptance criteria

`aegis doctor` initializes local metadata. `aegis demo` runs fixture → candidate → dual decisions → conflict resolution → allocation → next-open fill → account → report. Unit and integration tests enforce time, capital, board-lot, conflict and LLM boundaries.
