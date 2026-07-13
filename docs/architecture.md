# Architecture

## Dependency direction

```text
apps (CLI / API / worker)
  -> agent_core (orchestration, text-only LLM boundary)
  -> quant_core (deterministic candidates and decisions)
  -> portfolio_core (allocation, orders, paper broker, ledger)
  -> data_core (PIT evidence, snapshots, provider, storage)

eval_core observes all layers but does not make trading decisions.
```

The domain is framework-independent. A later LangGraph adapter may call `ResearchOrchestrator`; it must not redefine scoring, allocation, fills, or accounting. MCP servers will expose narrow tools over the same interfaces.

## Storage boundary

Phase 1 initializes DuckDB metadata only. The intended deployment uses PostgreSQL for users/jobs/accounts and DuckDB/Parquet for market data, factors, evidence snapshots and backtest inputs. Repositories/providers keep persistence replaceable.

## Application boundary

- CLI is the Phase 1 executable adapter.
- FastAPI exposes liveness only; long tasks will be queued later.
- Worker is a no-job seam, preventing accidental scheduling or live calls.
- A future Web client consumes the API and never reimplements financial rules.

## Trust boundary

Deterministic code owns values, scores, confidence mapping, weights, quantities, prices, fees, fills and P&L. `LLMProvider.explain()` accepts facts and risks and returns text only. Provider output cannot mutate immutable decision models.
