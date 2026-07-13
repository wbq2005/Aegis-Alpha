from __future__ import annotations

from fastapi import FastAPI

app = FastAPI(title="AegisAlpha API", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Phase 1 liveness endpoint; analysis jobs arrive in a later phase."""
    return {"status": "ok", "trading_mode": "paper-only"}
