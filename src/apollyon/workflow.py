"""Workflow engine: governed task lifecycle with operator-labeled review.

Authority model (v0.1). Approving a recommendation records a decision.
It does not execute anything. A verified or deployed label with no
evidence refs is recorded and also marked unwitnessed. That mark is
not a block.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from apollyon.inheritance import judge
from apollyon.models import (
    AuthorityError,
    EvidenceStatus,
    InvalidTransition,
    Lifecycle,
    Recommendation,
    ReviewOutcome,
    Task,
    require_boundary,
)
from apollyon.storage import Ledger

APOLLYON_ACTOR = "apollyon"
DEFAULT_LEDGER_PATH = "data/apollyon/ledger.jsonl"


class WorkflowEngine:
    """Rebuilds state by replaying the ledger; every mutation appends."""

    def __init__(self, ledger_path: str = DEFAULT_LEDGER_PATH) -> None:
        self.ledger = Ledger(ledger_path)
        self.tasks: dict[str, Task] = {}
        self.recommendations: dict[str, Recommendation] = {}
        self.reviews: list[ReviewOutcome] = []
        self._replay()

    def _replay(self) -> None:
        for event in self.ledger.events():
            self._apply(event.kind, event.payload, event.timestamp)

    def _apply(self, kind: str, payload: dict[str, Any], timestamp: str) -> None:
        if kind == "task.created":
            self.tasks[payload["id"]] = Task(
                id=payload["id"],
                objective=payload["objective"],
                scope=payload["scope"],
                owner=payload["owner"],
                stop_condition=payload["stop_condition"],
                evidence_refs=list(payload.get("evidence_refs", [])),
                lifecycle=payload.get("lifecycle", Lifecycle.INTAKE),
                evidence_status=payload.get(
                    "evidence_status", EvidenceStatus.PROPOSED
                ),
                created_at=payload.get("created_at", ""),
                updated_at=payload.get("updated_at", ""),
            )
        elif kind == "task.lifecycle.transition":
            task = self.tasks[payload["task_id"]]
            task.lifecycle = payload["to"]
            task.updated_at = timestamp
        elif kind == "task.evidence_status.set":
            task = self.tasks[payload["task_id"]]
            task.evidence_status = payload["status"]
            task.evidence_refs.extend(payload.get("evidence_refs_added", []))
            task.updated_at = timestamp
        elif kind in {"status.unwitnessed", "inheritance.quarantined"}:
            return
        elif kind == "inheritance.accepted":
            task = self.tasks[payload["task_id"]]
            task.evidence_refs.extend(payload.get("evidence_refs", []))
            task.updated_at = timestamp
        elif kind == "recommendation.submitted":
            self.recommendations[payload["id"]] = Recommendation(
                id=payload["id"],
                task_id=payload["task_id"],
                summary=payload["summary"],
                proposed_action=payload["proposed_action"],
                evidence_refs=list(payload.get("evidence_refs", [])),
                submitted_by=payload.get("submitted_by", APOLLYON_ACTOR),
                submitted_at=payload.get("submitted_at", ""),
                decision=payload.get("decision", "pending"),
            )
        elif kind == "review.recorded":
            self.recommendations[payload["recommendation_id"]].decision = (
                payload["decision"]
            )
            self.reviews.append(
                ReviewOutcome(
                    recommendation_id=payload["recommendation_id"],
                    decision=payload["decision"],
                    decided_by=payload["decided_by"],
                    rationale=payload.get("rationale", ""),
                    evidence_refs=list(payload.get("evidence_refs", [])),
                    decided_at=timestamp,
                )
            )
        else:
            raise ValueError(f"unknown ledger event kind: {kind}")

    def create_task(
        self,
        objective: str,
        scope: str,
        owner: str,
        stop_condition: str,
        evidence_refs: list[str] | None = None,
        task_id: str | None = None,
    ) -> Task:
        if task_id is None:
            task_id = f"task-{len(self.tasks) + 1:04d}"
        if task_id in self.tasks:
            raise ValueError(f"task id already exists: {task_id}")
        task = Task(
            id=task_id,
            objective=require_boundary("objective", objective),
            scope=require_boundary("scope", scope),
            owner=require_boundary("owner", owner),
            stop_condition=require_boundary("stop_condition", stop_condition),
            evidence_refs=list(evidence_refs or []),
        )
        self.ledger.append(
            "task.created",
            {
                **asdict(task),
                "created_at": task.created_at,
                "updated_at": task.updated_at,
            },
        )
        self.tasks[task.id] = task
        return task

    def advance_lifecycle(self, task_id: str, to_state: str) -> Task:
        if to_state not in Lifecycle.ALL:
            raise InvalidTransition(f"unknown lifecycle state: {to_state}")
        task = self._require_task(task_id)
        allowed = Lifecycle.TRANSITIONS[task.lifecycle]
        if to_state not in allowed:
            raise InvalidTransition(
                f"lifecycle transition {task.lifecycle} -> {to_state} not allowed "
                f"(allowed: {sorted(allowed) or ['none; terminal state']})"
            )
        event = self.ledger.append(
            "task.lifecycle.transition",
            {"task_id": task_id, "from": task.lifecycle, "to": to_state},
        )
        task.lifecycle = to_state
        task.updated_at = event.timestamp
        return task

    def set_evidence_status(
        self, task_id: str, status: str, evidence_refs: list[str] | None = None
    ) -> Task:
        if status not in EvidenceStatus.ALL:
            raise InvalidTransition(f"unknown evidence status: {status}")
        task = self._require_task(task_id)
        if (
            task.evidence_status == EvidenceStatus.CONFLICT
            and status != EvidenceStatus.CONFLICT
        ):
            raise InvalidTransition(
                "conflict is sticky; a rogue status cannot overwrite it"
            )
        new_refs = list(evidence_refs or [])
        event = self.ledger.append(
            "task.evidence_status.set",
            {
                "task_id": task_id,
                "status": status,
                "evidence_refs_added": new_refs,
            },
        )
        task.evidence_status = status
        task.evidence_refs.extend(new_refs)
        task.updated_at = event.timestamp
        if status in {EvidenceStatus.VERIFIED, EvidenceStatus.DEPLOYED} and not task.evidence_refs:
            self.ledger.append(
                "status.unwitnessed",
                {"task_id": task_id, "status": status},
            )
        return task

    def ingest_inheritance(self, task_id: str, record: dict | None) -> dict:
        """Record a worthy inheritance or quarantine it. Executes nothing."""
        self._require_task(task_id)
        record = record or {}
        decision = judge(record)
        accepted = decision["disposition"] == "ACCEPT"
        payload = {
            "task_id": task_id,
            "source_ref": str(record.get("source_ref", "")),
            "claim": str(record.get("claim", "")),
            "disposition": decision["disposition"],
            "reasons": decision["reasons"],
            "evidence_refs": list(record.get("evidence_refs") or []),
        }
        kind = "inheritance.accepted" if accepted else "inheritance.quarantined"
        event = self.ledger.append(kind, payload)
        if accepted:
            task = self.tasks[task_id]
            task.evidence_refs.extend(payload["evidence_refs"])
            task.updated_at = event.timestamp
        decision["event_kind"] = kind
        return decision

    def submit_recommendation(
        self,
        task_id: str,
        summary: str,
        proposed_action: str,
        evidence_refs: list[str] | None = None,
    ) -> Recommendation:
        self._require_task(task_id)
        rec_id = f"rec-{len(self.recommendations) + 1:04d}"
        rec = Recommendation(
            id=rec_id,
            task_id=task_id,
            summary=summary,
            proposed_action=proposed_action,
            evidence_refs=list(evidence_refs or []),
            submitted_by=APOLLYON_ACTOR,
        )
        self.ledger.append(
            "recommendation.submitted",
            {
                "id": rec.id,
                "task_id": rec.task_id,
                "summary": rec.summary,
                "proposed_action": rec.proposed_action,
                "evidence_refs": rec.evidence_refs,
                "submitted_by": rec.submitted_by,
                "submitted_at": rec.submitted_at,
                "decision": rec.decision,
            },
        )
        self.recommendations[rec.id] = rec
        return rec

    def record_review(
        self,
        recommendation_id: str,
        decision: str,
        decided_by: str,
        rationale: str = "",
        evidence_refs: list[str] | None = None,
    ) -> ReviewOutcome:
        if decision not in {"approved", "rejected"}:
            raise ValueError("decision must be 'approved' or 'rejected'")
        if not decided_by or decided_by.strip().lower() == APOLLYON_ACTOR:
            raise AuthorityError(
                "review decisions require an operator label other than the "
                "engine's reserved name (a label check, not authenticated "
                "authority)"
            )
        rec = self.recommendations.get(recommendation_id)
        if rec is None:
            raise ValueError(f"unknown recommendation: {recommendation_id}")
        if rec.is_decided:
            raise AuthorityError(
                f"recommendation {recommendation_id} already decided "
                f"({rec.decision}); decisions are append-only"
            )
        event = self.ledger.append(
            "review.recorded",
            {
                "recommendation_id": recommendation_id,
                "decision": decision,
                "decided_by": decided_by,
                "rationale": rationale,
                "evidence_refs": list(evidence_refs or []),
            },
        )
        outcome = ReviewOutcome(
            recommendation_id=recommendation_id,
            decision=decision,
            decided_by=decided_by,
            rationale=rationale,
            evidence_refs=list(evidence_refs or []),
            decided_at=event.timestamp,
        )
        rec.decision = decision
        self.reviews.append(outcome)
        return outcome

    def _require_task(self, task_id: str) -> Task:
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id}")
        return task
