# Roadmap

## Phase 0/1 — current

Architecture, contracts, fictional deterministic demo, CLI, API/worker seams, local DuckDB metadata, tests and engineering tooling.

## Phase 2 — trusted data foundation

Add provider contracts for CSI 300 membership history, adjusted daily bars, trading calendar, corporate actions, statements and official announcements. Implement AKShare research adapter, optional Tushare reconciler, raw/normalized Parquet layers, DuckDB catalogs, data-quality reports, retries/cache, source health, PIT snapshots and integration fixtures captured under permitted terms. Still no LLM-driven decisions.

## Phase 3

Deterministic short/long screeners, market regime, liquidity and announcement-risk gates, factor definitions and baseline reports.

## Phase 4

PIT backtest plus forward paper trading, A-share market rules, fees, benchmark comparison, experiment/version freezing and risk reports.

## Phase 5+

Provider-agnostic LLM gateway, low-cost default routing, selective strong-model review, announcement RAG, thesis memory, Agent evals, then local Web, invite-only deployment and compliance-reviewed public experience.
# Phase 3: deterministic screeners and backtest-ready features

Phase 3 must remain deterministic and consume only repository-approved, PIT-valid records.

1. Define adjusted-price policy using corporate actions and versioned factors; prohibit time-varying forward-adjusted history from leaking future actions.
2. Add suspension, ST/risk-warning, listing-age, liquidity and limit-up/limit-down tradability datasets.
3. Build market-regime features against CSI 300 with explicit benchmark timestamps.
4. Implement short-horizon baseline features: trend, momentum, volume breakout, ATR risk and liquidity.
5. Implement long-horizon baseline features: quality, growth, valuation, cash flow and leverage, using announcement-time-correct financials.
6. Add deterministic factor normalization, missing-data policy and factor lineage.
7. Add universe construction from current snapshots plus user watchlists; historical backtests stay blocked until reliable historical constituents exist.
8. Implement screener outputs with data coverage, exclusions, evidence IDs and quality gates.
9. Add PIT backtest input builder, next-session execution contract, fees and benchmark comparison without introducing new strategies beyond the baselines.
10. Add property/regression tests for factor math, look-ahead prevention and conflict exclusion.

LLM decisions, React/Next.js, broker connectivity and public deployment remain out of scope.
