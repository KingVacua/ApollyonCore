"""Read-only board snapshot for a future dashboard bind.

This is not the Computer-task dashboard. The snapshot does not open a
network connection. A verified or deployed status with no evidence refs
is marked witness=missing. That mark is not enforcement.
"""
from __future__ import annotations

import json
from typing import Any

from apollyon.proposed import component_record

BINDING = "UNBOUND"
ARTIFACT_STATUS = "NOT_FOUND"
ROOMS = (
    "Lists",
    "Work",
    "Programs",
    "Dampener",
    "Company",
    "Ledger",
    "Recommendations",
    "Proposed",
)


def build_snapshot(engine: Any) -> dict[str, Any]:
    quarantine_count: dict[str, int] = {}
    for event in engine.ledger.events():
        if event.kind == "inheritance.quarantined":
            task_id = event.payload.get("task_id", "")
            quarantine_count[task_id] = quarantine_count.get(task_id, 0) + 1
    tasks = []
    for task in engine.tasks.values():
        unwitnessed = task.evidence_status in {"verified", "deployed"} and not task.evidence_refs
        tasks.append(
            {
                "id": task.id,
                "objective": task.objective,
                "scope": task.scope,
                "owner": task.owner,
                "lifecycle": task.lifecycle,
                "evidence_status": task.evidence_status,
                "witness": "missing" if unwitnessed else "ok",
                "quarantine_count": quarantine_count.get(task.id, 0),
                "room": "Work",
            }
        )
    return {
        "schema": "vacuainterval.board_snapshot.v0",
        "binding": BINDING,
        "artifact_status": ARTIFACT_STATUS,
        "artifact_note": (
            "Computer dashboard artifact body was not available. "
            "witness=missing is a label, not a block."
        ),
        "rooms": list(ROOMS),
        "tasks": tasks,
        "recommendations": [
            {
                "id": rec.id,
                "task_id": rec.task_id,
                "summary": rec.summary,
                "decision": rec.decision,
                "room": "Recommendations",
            }
            for rec in engine.recommendations.values()
        ],
        "ledger": {
            "length": len(engine.ledger),
            "checkpoint": engine.ledger.checkpoint_status(),
            "room": "Ledger",
        },
        "proposed": component_record(),
        "executes": False,
    }


def write_snapshot(engine: Any, path: str) -> str:
    payload = build_snapshot(engine)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    from pathlib import Path
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return str(target)
