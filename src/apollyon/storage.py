"""Append-only, hash-chained event ledger.

This is a local tamper-evident record, not tamper-proof evidence: an
operator with file access can rewrite history, and the chain only helps
detect accidental corruption or unrecorded edits. Independent host-level
enforcement (SEEL) remains a proposal, not an installed control.

A sidecar checkpoint records the chain head after each append. A later
load detects a shorter or rewritten chain if that sidecar remains.
Deleting the sidecar and the ledger together is not detectable here.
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

    @property
    def checkpoint_path(self) -> Path:
        return self.path.with_name(self.path.name + ".checkpoint.json")

    # -- construction ------------------------------------------------

    def _load(self) -> None:
        self._events = self._read_disk()

    def _read_disk(self) -> list[Event]:
        """Parse and verify the on-disk chain WITHOUT touching the cache."""
        events: list[Event] = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                events.append(self._parse_line(line))
        self._verify_chain(events)
        self._verify_checkpoint(events)
        return events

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

    def _verify_chain(self, events: list[Event]) -> None:
        prev = ""
        for i, event in enumerate(events):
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

    def _read_checkpoint(self) -> dict[str, Any] | None:
        if not self.checkpoint_path.exists():
            return None
        return json.loads(self.checkpoint_path.read_text(encoding="utf-8"))

    def _verify_checkpoint(self, events: list[Event]) -> None:
        checkpoint = self._read_checkpoint()
        if checkpoint is None:
            return
        head_hash = events[-1].event_hash if events else ""
        head_seq = events[-1].seq if events else -1
        if (
            checkpoint.get("length") != len(events)
            or checkpoint.get("head_hash") != head_hash
            or checkpoint.get("head_seq") != head_seq
        ):
            raise ValueError(
                "ledger checkpoint does not match the chain; trailing "
                "deletion or rewrite detected"
            )

    def checkpoint_status(self) -> dict[str, Any]:
        checkpoint = self._read_checkpoint()
        if checkpoint is None:
            return {"present": False, "matches_loaded_chain": False}
        return {
            "present": True,
            "matches_loaded_chain": True,
            "length": checkpoint.get("length"),
            "head_seq": checkpoint.get("head_seq"),
            "head_hash": checkpoint.get("head_hash"),
        }

    def _write_checkpoint(self) -> None:
        if not self._events:
            return
        head = self._events[-1]
        body = {
            "head_hash": head.event_hash,
            "head_seq": head.seq,
            "length": len(self._events),
            "note": "Local sidecar only. Not a SEEL anchor.",
        }
        self.checkpoint_path.write_text(
            json.dumps(body, sort_keys=True) + "\n",
            encoding="utf-8",
        )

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

    def _check_disk_agreement(self) -> None:
        """Raise if the on-disk ledger no longer matches the loaded cache.

        Truncation or external appends since load make further appends
        unsafe; the caller must build a fresh engine from the file.
        """
        disk = self._read_disk()
        cached_head = self._events[-1].event_hash if self._events else ""
        disk_head = disk[-1].event_hash if disk else ""
        if (len(self._events), cached_head) != (len(disk), disk_head):
            raise ValueError(
                "ledger changed on disk since load (truncated or externally "
                "appended); build a fresh engine from the file before "
                "further appends"
            )

    def append(self, kind: str, payload: dict[str, Any]) -> Event:
        self._check_disk_agreement()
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
        self._write_checkpoint()
        return event

    # -- reads ---------------------------------------------------------

    def __iter__(self) -> Iterator[Event]:
        return iter(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def verify(self) -> bool:
        """Re-verify the on-disk chain without replacing cached state.

        Validates the disk chain into a temporary list and compares it to
        the loaded cache. Raises ValueError on tampering or on any on-disk
        change (including truncation or external appends) since this
        ledger was loaded. The cache is never replaced here, so a failed
        check fails again on every later attempt until a fresh engine is
        built from the file.
        """
        disk = self._read_disk()
        cached_head = self._events[-1].event_hash if self._events else ""
        disk_head = disk[-1].event_hash if disk else ""
        if (len(self._events), cached_head) != (len(disk), disk_head):
            raise ValueError(
                "ledger changed on disk since load (truncated or externally "
                "appended); build a fresh engine from the file before "
                "further appends"
            )
        return True

    def events(self) -> list[Event]:
        return list(self._events)
