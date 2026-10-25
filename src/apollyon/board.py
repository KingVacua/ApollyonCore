"""Read-only board snapshot for a future dashboard bind.

This is not the Computer-task dashboard. That artifact body was not in
Project Files, Google Drive, GitHub, or Gmail when this export was added.
The snapshot does not open a network connection.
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
    checkpoint = engine.ledger.checkpoint_status()
    tasks = []
    for task in engine.tasks.values():
        tasks.append(
            {
                "id": task.id,
                "objective": task.objective,
                "scope": task.scope,
                "owner": task.owner,
                "lifecycle": task.lifecycle,
                "evidence_status": task.evidence_status,
                "room": "Work",
            }
        )
    return {
        "schema": "vacuainterval.board_snapshot.v0",
        "binding": BINDING,
        "artifact_status": ARTIFACT_STATUS,
        "artifact_note": (
            "Computer dashboard artifact body was not available. "
            "This file is a local export only. It does not prove a live UI."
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
            "checkpoint": checkpoint,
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
