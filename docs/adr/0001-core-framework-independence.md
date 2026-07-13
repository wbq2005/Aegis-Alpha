# ADR 0001: Keep the financial core independent of Agent frameworks

- Status: Accepted
- Date: 2026-07-14

## Context

Agent frameworks change quickly and encourage business state to leak into graph nodes. Financial correctness, PIT behavior and account invariants need stable, directly testable contracts.

## Decision

Data access, calculations, decisions, allocation, brokerage simulation and accounting are plain typed Python services. LangGraph may later adapt the orchestration seam, and MCP may expose service methods, but neither owns domain rules or state truth. The LLM interface remains text-only for Phase 1.

## Consequences

The CLI, API, worker, tests and future Web share one core. Framework replacement is inexpensive and deterministic tests run without model/network dependencies. Adapter code is slightly more explicit, which is an accepted cost for auditability.
