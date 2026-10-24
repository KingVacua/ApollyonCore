"""Append-only, hash-chained event ledger.

This is a local tamper-evident record, not tamper-proof evidence: an
operator with file access can rewrite history, and the chain only helps
detect accidental corruption or unrecorded edits. Independent host-level
enforcement (SEEL) remains a proposal, not an installed control.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class Event:
    seq: int
    kind: str
    payload: dict[str, Any]
    timestamp: str
    prev_hash: str
    event_hash: str

    def to_line(self) -> str:
        return json.dumps(
            {
                "seq": self.seq,
                "kind": self.kind,
                "payload": self.payload,
                "timestamp": self.timestamp,
                "prev_hash": self.prev_hash,
                "event_hash": self.event_hash,
            },
            sort_keys=True,
        )


class Ledger:
    """JSONL append-only ledger with a SHA-256 hash chain."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._events: list[Event] = []
        self._load()

    # -- construction ------------------------------------------------

    def _load(self) -> None:
        self._events = []
        if not self.path.exists():
            return
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            self._events.append(self._parse_line(line))
        self._verify_chain()

    @staticmethod
    def _parse_line(line: str) -> Event:
        data = json.loads(line)
        return Event(
            seq=data["seq"],
            kind=data["kind"],
            payload=data["payload"],
            timestamp=data["timestamp"],
            prev_hash=data["prev_hash"],
            event_hash=data["event_hash"],
        )

    def _verify_chain(self) -> None:
        prev = ""
        for i, event in enumerate(self._events):
            if event.seq != i:
                raise ValueError(
                    f"ledger sequence broken at event {event.seq} "
                    f"(expected {i}); file may be corrupt or edited"
                )
            if event.prev_hash != prev:
                raise ValueError(
                    f"ledger hash chain broken at event {event.seq}; "
                    "unrecorded modification detected"
                )
            expected = self._compute_hash(event)
            if event.event_hash != expected:
                raise ValueError(
                    f"ledger event {event.seq} hash mismatch; "
                    "unrecorded modification detected"
                )
            prev = event.event_hash

    @staticmethod
    def _compute_hash(event: Event) -> str:
        body = json.dumps(
            {
                "seq": event.seq,
                "kind": event.kind,
                "payload": event.payload,
                "timestamp": event.timestamp,
                "prev_hash": event.prev_hash,
            },
            sort_keys=True,
        )
        return _hash(body)

    # -- writes --------------------------------------------------------

    def append(self, kind: str, payload: dict[str, Any]) -> Event:
        if self._events:
            prev = self._events[-1].event_hash
            seq = self._events[-1].seq + 1
        else:
            prev = ""
            seq = 0
        event = Event(
            seq=seq,
            kind=kind,
            payload=payload,
            timestamp=_now(),
            prev_hash=prev,
            event_hash="",
        )
        event.event_hash = self._compute_hash(event)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(event.to_line() + "\n")
        self._events.append(event)
        return event

    # -- reads ---------------------------------------------------------

    def __iter__(self) -> Iterator[Event]:
        return iter(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def verify(self) -> bool:
        """Re-verify the on-disk chain and detect external modification.

        Reloads and verifies the chain from disk. Raises ValueError on
        tampering or on any on-disk change (including truncation or
        external appends) since this ledger was loaded — the caller must
        reload state rather than continue appending from stale cache.
        """
        cached_len = len(self._events)
        cached_head = self._events[-1].event_hash if self._events else ""
        self._load()  # re-reads and verifies the chain from disk
        disk_len = len(self._events)
        disk_head = self._events[-1].event_hash if self._events else ""
        if (cached_len, cached_head) != (disk_len, disk_head):
            raise ValueError(
                "ledger changed on disk since load (truncated or externally "
                "appended); reload state before further appends"
            )
        return True

    def events(self) -> list[Event]:
        return list(self._events)
