"""Append-only, hash-chained event ledger with posting-order semantics.

Every incoming item (seal / reveal / alias confirmation / class-open request)
is posted exactly once under a lock and receives a contiguous ``seq`` in the
actual order of 入账 (posting). The JSONL file is fsynced per append so the
ledger is the durable source of truth. A SHA-256 chain links every record to
its predecessor; ``verify_chain`` detects any rewrite.

Point-in-time scores are obtained by replaying the ledger prefix through the
pure reducer in :mod:`blindtest.engine`.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .camap import canonical_json, sha256_text


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Ledger:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else None
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []
        self._prev_hash = "0" * 64
        if self.path is not None and self.path.exists():
            self._load()

    def _load(self) -> None:
        assert self.path is not None
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    self._events.append(json.loads(line))
        if self._events:
            self._prev_hash = self._events[-1]["record_hash"]

    @property
    def events(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def post(self, kind: str, payload: dict[str, Any], *, occurred_at: str | None = None) -> dict[str, Any]:
        """Append one ledger record. Thread-safe; seq is the posting order."""
        with self._lock:
            seq = len(self._events) + 1
            record = {
                "seq": seq,
                "ledger_id": str(uuid.uuid4()),
                "kind": kind,
                "posted_at": utc_now_iso(),
                "occurred_at": occurred_at or utc_now_iso(),
                "payload": payload,
                "prev_hash": self._prev_hash,
            }
            record["record_hash"] = sha256_text(canonical_json(
                {k: record[k] for k in ("seq", "ledger_id", "kind", "posted_at", "occurred_at", "payload", "prev_hash")}
            ))
            self._events.append(record)
            self._prev_hash = record["record_hash"]
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                    fh.flush()
                    os.fsync(fh.fileno())
            return record

    def verify_chain(self) -> list[int]:
        """Return the seq numbers whose hash chain is broken (empty = valid)."""
        broken: list[int] = []
        prev = "0" * 64
        for rec in self._events:
            expected = sha256_text(canonical_json(
                {k: rec[k] for k in ("seq", "ledger_id", "kind", "posted_at", "occurred_at", "payload", "prev_hash")}
            ))
            if rec["prev_hash"] != prev or rec["record_hash"] != expected:
                broken.append(rec["seq"])
            prev = rec["record_hash"]
        return broken

    def readback(self, reducer: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]],
                 initial: dict[str, Any], up_to_seq: int | None = None) -> dict[str, Any]:
        """Replay ledger prefix (default: all) through ``reducer``."""
        state = json.loads(json.dumps(initial))  # deep copy via JSON-safe state
        for rec in self._events:
            if up_to_seq is not None and rec["seq"] > up_to_seq:
                break
            state = reducer(state, rec)
        return state

    @classmethod
    def from_records(cls, records: Iterable[dict[str, Any]]) -> "Ledger":
        """Build an in-memory ledger from already-posted records (tests)."""
        ledger = cls(path=None)
        for rec in records:
            ledger._events.append(dict(rec))
        if ledger._events:
            ledger._prev_hash = ledger._events[-1]["record_hash"]
        return ledger
