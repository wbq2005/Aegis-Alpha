from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
from pydantic import BaseModel

from packages.data_core.utils import canonical_json, content_hash


class ImmutableRawDataError(RuntimeError):
    pass


class RawSnapshotStore:
    """Immutable provider snapshots partitioned by provider, dataset and fetch date."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def partition_for(
        self,
        provider: str,
        dataset: str,
        fetched_at: datetime,
        request_fingerprint: str,
    ) -> Path:
        return (
            self.root
            / provider.lower()
            / dataset.lower()
            / fetched_at.date().isoformat()
            / request_fingerprint[:24]
        )

    def write(
        self,
        *,
        provider: str,
        dataset: str,
        fetched_at: datetime,
        request_fingerprint: str,
        payload: Any,
    ) -> tuple[Path, str]:
        serialized = canonical_json(payload)
        digest = content_hash(payload)
        path = (
            self.partition_for(provider, dataset, fetched_at, request_fingerprint)
            / f"{digest[:32]}.json"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            existing = path.read_text(encoding="utf-8")
            if existing != serialized:
                raise ImmutableRawDataError(
                    f"raw snapshot already exists with different content: {path}"
                )
            return path, digest
        path.write_text(serialized, encoding="utf-8", newline="\n")
        return path, digest


class ProviderCache:
    """Small normalized-response cache; raw snapshots remain the audit source of truth."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, provider: str, endpoint: str, fingerprint: str) -> Path:
        safe_endpoint = endpoint.replace("/", "_").replace("\\", "_")
        return self.root / provider.lower() / safe_endpoint / f"{fingerprint}.json"

    def get(
        self,
        provider: str,
        endpoint: str,
        fingerprint: str,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> list[dict[str, Any]] | None:
        path = self._path(provider, endpoint, fingerprint)
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        cached_at = datetime.fromisoformat(str(payload["cached_at"]))
        if (now - cached_at).total_seconds() > ttl_seconds:
            return None
        records = payload.get("records")
        return records if isinstance(records, list) else None

    def put(
        self,
        provider: str,
        endpoint: str,
        fingerprint: str,
        *,
        cached_at: datetime,
        records: list[dict[str, Any]],
    ) -> Path:
        path = self._path(provider, endpoint, fingerprint)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            canonical_json({"cached_at": cached_at, "records": records}),
            encoding="utf-8",
            newline="\n",
        )
        return path


class NormalizedParquetStore:
    """Immutable Parquet batches for large normalized datasets."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def write_models(
        self,
        *,
        dataset: str,
        provider: str,
        fetched_at: datetime,
        records: Sequence[BaseModel],
    ) -> Path | None:
        if not records:
            return None
        payloads = [item.model_dump(mode="json") for item in records]
        digest = content_hash(payloads)
        target = (
            self.root
            / dataset
            / f"source={provider.lower()}"
            / f"fetch_date={fetched_at.date().isoformat()}"
            / f"{digest}.parquet"
        )
        if target.exists():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_suffix(".ndjson.tmp")
        staging.write_text(
            "\n".join(canonical_json(payload) for payload in payloads),
            encoding="utf-8",
            newline="\n",
        )
        source_sql = str(staging.resolve()).replace("'", "''")
        target_sql = str(target.resolve()).replace("'", "''")
        try:
            with duckdb.connect() as connection:
                connection.execute(
                    f"""
                    COPY (SELECT * FROM read_json_auto('{source_sql}', format='newline_delimited'))
                    TO '{target_sql}' (FORMAT PARQUET, COMPRESSION ZSTD)
                    """
                )
        finally:
            staging.unlink(missing_ok=True)
        return target


class PITSnapshotStore:
    """Immutable materializations of repository-filtered PIT query results."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def write(
        self,
        *,
        dataset: str,
        as_of_time: datetime,
        query_key: str,
        records: Sequence[BaseModel],
    ) -> Path:
        payload = {
            "dataset": dataset,
            "as_of_time": as_of_time,
            "query_key": query_key,
            "records": [item.model_dump(mode="json") for item in records],
        }
        digest = content_hash(payload)
        path = (
            self.root
            / dataset
            / f"as_of_date={as_of_time.date().isoformat()}"
            / f"{digest}.json"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = canonical_json(payload)
        if path.exists() and path.read_text(encoding="utf-8") != serialized:
            raise ImmutableRawDataError(f"PIT snapshot collision: {path}")
        if not path.exists():
            path.write_text(serialized, encoding="utf-8", newline="\n")
        return path
