"""MCLL Session Mesh v0.1. Approved rule APR-MCLL-001. Not story canon."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

LOGICAL_SESSION = "LS-VACUA-001"
LEDGER_PATH = "data/session-mesh/LS-VACUA-001.json"
APPROVAL_ID = "APR-MCLL-001"
WEIGHTS = {
    "conflict": 100,
    "canon": 80,
    "approved_rule": 70,
    "open_question": 50,
    "proposal": 20,
    "experiment": 10,
    "superseded": 0,
}
CANON_STATUSES = {"canon", "approved_rule"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass
class Record:
    id: str
    kind: str
    status: str
    text: str
    source: str
    session_id: str
    created_at: str = field(default_factory=_now)
    depends_on: list[str] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    approval_id: str | None = None

    def to_dict(self) -> dict:
        data = asdict(self)
        data["hash"] = _hash(self.text)
        return data


class SessionMesh:
    """One logical session. Windows are nodes. Ledger is the memory."""

    def __init__(self, path: str | Path = LEDGER_PATH):
        self.path = Path(path)
        self.records: list[Record] = []
        self.nodes: set[str] = set()
        if self.path.exists():
            self.load()

    def load(self) -> None:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.nodes = set(raw.get("nodes", []))
        self.records = [Record(**{k: v for k, v in item.items() if k != "hash"}) for item in raw.get("records", [])]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "logical_session": LOGICAL_SESSION,
            "ledger_path": LEDGER_PATH,
            "approval_id": APPROVAL_ID,
            "nodes": sorted(self.nodes),
            "records": [r.to_dict() for r in self.records],
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def join(self, session_id: str) -> str:
        self.nodes.add(session_id)
        self.save()
        return LOGICAL_SESSION

    def append(self, record: Record) -> Record:
        if any(r.id == record.id for r in self.records):
            raise ValueError(f"duplicate id {record.id}")
        if record.status in CANON_STATUSES and not record.approval_id:
            raise ValueError("canon or approved_rule requires approval_id")
        self.records.append(record)
        self.nodes.add(record.session_id)
        self.save()
        return record

    def conflicts(self) -> list[tuple[Record, Record]]:
        found = []
        superseded = {sid for r in self.records for sid in r.supersedes}
        live = [r for r in self.records if r.id not in superseded and r.status != "superseded"]
        for i, a in enumerate(live):
            for b in live[i + 1 :]:
                if a.kind == b.kind and a.text != b.text and set(a.depends_on) & set(b.depends_on):
                    found.append((a, b))
        return found

    def allocate(self, limit: int) -> list[Record]:
        """Rank memory. Never evict a unique unresolved conflict."""
        superseded = {sid for r in self.records for sid in r.supersedes}
        unique_conflicts = [r for r in self.records if r.status == "conflict" and r.id not in superseded]
        ranked = sorted(
            self.records,
            key=lambda r: (WEIGHTS.get(r.status, 0), r.created_at),
            reverse=True,
        )
        kept: list[Record] = []
        seen_hash: set[str] = set()
        for r in unique_conflicts + ranked:
            if r in kept or r.id in superseded:
                continue
            digest = _hash(r.text)
            if digest in seen_hash and r.status != "conflict":
                continue
            seen_hash.add(digest)
            kept.append(r)
            if len(kept) >= limit and all(c in kept for c in unique_conflicts):
                break
        return kept

    def handoff(self, session_id: str, completed: str, next_actions: Iterable[str]) -> Record:
        text = json.dumps({"completed": completed, "next": list(next_actions)}, ensure_ascii=False)
        rec = Record(
            id=f"HO-{_hash(session_id + text)}",
            kind="handoff",
            status="proposal",
            text=text,
            source=session_id,
            session_id=session_id,
        )
        return self.append(rec)
