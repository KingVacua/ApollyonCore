"""Workflow engine: governed task lifecycle with operator-labeled review.

Authority model (v0.1). Approving a recommendation records a decision.
It does not execute anything. A verified or deployed label with no
evidence refs is recorded and also marked unwitnessed. That mark is
not a block.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from apollyon.inheritance import judge
from apollyon.models import (
    MAX_TEXT_LENGTH,
    AuthorityError,
    EvidenceStatus,
    InvalidTransition,
    Lifecycle,
    Recommendation,
    ReviewOutcome,
    Task,
    require_boundary,
    validate_identifier,
)
from apollyon.storage import Ledger

APOLLYON_ACTOR = "apollyon"
DEFAULT_LEDGER_PATH = "data/apollyon/ledger.jsonl"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_refs(value: Any, name: str = "evidence_refs") -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list of strings")
    refs: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{name} must be a list of non-empty strings")
        if (
            len(item) > MAX_TEXT_LENGTH
            or not item.isascii()
            or any(ord(char) < 32 or ord(char) == 127 for char in item)
        ):
            raise ValueError(f"{name} contains unsupported or too-long text")
        refs.append(item)
    return refs


def _require_text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required and cannot be blank")
    return value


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
            try:
                self._apply(event.kind, event.payload, event.timestamp)
            except (
                KeyError,
                TypeError,
                AttributeError,
                ValueError,
                InvalidTransition,
                AuthorityError,
            ) as exc:
                raise ValueError(
                    f"{self.ledger.path}: invalid {event.kind} event at seq "
                    f"{event.seq}: {exc}"
                ) from exc

    def _apply(self, kind: str, payload: dict[str, Any], timestamp: str) -> None:
        if kind == "task.created":
            task_id = validate_identifier("task id", payload.get("id"))
            if task_id in self.tasks:
                raise ValueError(f"duplicate task id in ledger: {task_id}")
            lifecycle = payload.get("lifecycle", Lifecycle.INTAKE)
            if not isinstance(lifecycle, str) or lifecycle not in Lifecycle.ALL:
                raise ValueError(f"unknown lifecycle state in ledger: {lifecycle!r}")
            status = payload.get("evidence_status", EvidenceStatus.PROPOSED)
            if not isinstance(status, str) or status not in EvidenceStatus.ALL:
                raise ValueError(f"unknown evidence status in ledger: {status!r}")
            created_at = payload.get("created_at", "")
            updated_at = payload.get("updated_at", "")
            if not isinstance(created_at, str) or not isinstance(updated_at, str):
                raise ValueError("task timestamps must be strings")
            self.tasks[task_id] = Task(
                id=task_id,
                objective=require_boundary("objective", payload.get("objective")),
                scope=require_boundary("scope", payload.get("scope")),
                owner=require_boundary("owner", payload.get("owner")),
                stop_condition=require_boundary(
                    "stop_condition", payload.get("stop_condition")
                ),
                evidence_refs=_validate_refs(payload.get("evidence_refs", [])),
                lifecycle=lifecycle,
                evidence_status=status,
                created_at=created_at,
                updated_at=updated_at,
            )
        elif kind == "task.lifecycle.transition":
            task_id = validate_identifier("task id", payload.get("task_id"))
            task = self.tasks.get(task_id)
            if task is None:
                raise ValueError(f"unknown task: {task_id}")
            from_state = payload.get("from")
            if from_state is not None and from_state != task.lifecycle:
                raise ValueError(
                    f"lifecycle transition from {from_state!r} does not match "
                    f"current state {task.lifecycle!r}"
                )
            to_state = payload.get("to")
            if not isinstance(to_state, str) or to_state not in Lifecycle.ALL:
                raise ValueError(f"unknown lifecycle state: {to_state!r}")
            allowed = Lifecycle.TRANSITIONS[task.lifecycle]
            if to_state not in allowed:
                raise ValueError(
                    f"lifecycle transition {task.lifecycle} -> {to_state} "
                    "not allowed"
                )
            task.lifecycle = to_state
            task.updated_at = timestamp
        elif kind == "task.evidence_status.set":
            task_id = validate_identifier("task id", payload.get("task_id"))
            task = self.tasks.get(task_id)
            if task is None:
                raise ValueError(f"unknown task: {task_id}")
            status = payload.get("status")
            if not isinstance(status, str) or status not in EvidenceStatus.ALL:
                raise ValueError(f"unknown evidence status: {status!r}")
            if (
                task.evidence_status == EvidenceStatus.CONFLICT
                and status != EvidenceStatus.CONFLICT
            ):
                raise ValueError("conflict is sticky in ledger replay")
            task.evidence_status = status
            task.evidence_refs.extend(
                _validate_refs(payload.get("evidence_refs_added", []))
            )
            task.updated_at = timestamp
        elif kind in {"status.unwitnessed", "inheritance.quarantined"}:
            task_id = validate_identifier("task id", payload.get("task_id"))
            if task_id not in self.tasks:
                raise ValueError(f"unknown task: {task_id}")
            return
        elif kind == "inheritance.accepted":
            task_id = validate_identifier("task id", payload.get("task_id"))
            task = self.tasks.get(task_id)
            if task is None:
                raise ValueError(f"unknown task: {task_id}")
            task.evidence_refs.extend(_validate_refs(payload.get("evidence_refs", [])))
            task.updated_at = timestamp
        elif kind == "recommendation.submitted":
            rec_id = validate_identifier("recommendation id", payload.get("id"))
            if rec_id in self.recommendations:
                raise ValueError(f"duplicate recommendation id in ledger: {rec_id}")
            task_id = validate_identifier("task id", payload.get("task_id"))
            if task_id not in self.tasks:
                raise ValueError(f"unknown task: {task_id}")
            submitted_by = _require_text("submitted_by", payload.get("submitted_by"))
            submitted_at = _require_text("submitted_at", payload.get("submitted_at"))
            decision = payload.get("decision", "pending")
            if not isinstance(decision, str) or decision not in {
                "pending", "approved", "rejected"
            }:
                raise ValueError(f"unknown recommendation decision: {decision!r}")
            self.recommendations[rec_id] = Recommendation(
                id=rec_id,
                task_id=task_id,
                summary=_require_text("summary", payload.get("summary")),
                proposed_action=_require_text(
                    "proposed_action", payload.get("proposed_action")
                ),
                evidence_refs=_validate_refs(payload.get("evidence_refs", [])),
                submitted_by=submitted_by,
                submitted_at=submitted_at,
                decision=decision,
            )
        elif kind == "review.recorded":
            recommendation_id = validate_identifier(
                "recommendation id", payload.get("recommendation_id")
            )
            rec = self.recommendations.get(recommendation_id)
            if rec is None:
                raise ValueError(f"unknown recommendation: {recommendation_id}")
            if rec.is_decided:
                raise ValueError(
                    f"recommendation {recommendation_id} already decided "
                    f"({rec.decision})"
                )
            decision = payload.get("decision")
            if not isinstance(decision, str) or decision not in {
                "approved", "rejected"
            }:
                raise ValueError("decision must be 'approved' or 'rejected'")
            decided_by = payload.get("decided_by")
            if (
                not isinstance(decided_by, str)
                or not decided_by.strip()
                or decided_by.strip().lower() == APOLLYON_ACTOR
            ):
                raise AuthorityError(
                    "review decisions require an operator label other than "
                    "the engine's reserved name"
                )
            rationale = payload.get("rationale", "")
            if not isinstance(rationale, str):
                raise ValueError("rationale must be a string")
            self.recommendations[recommendation_id].decision = decision
            self.reviews.append(
                ReviewOutcome(
                    recommendation_id=recommendation_id,
                    decision=decision,
                    decided_by=decided_by,
                    rationale=rationale,
                    evidence_refs=_validate_refs(payload.get("evidence_refs", [])),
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
            index = len(self.tasks) + 1
            task_id = f"task-{index:04d}"
            while task_id in self.tasks:
                index += 1
                task_id = f"task-{index:04d}"
        else:
            task_id = validate_identifier("task id", task_id)
        if task_id in self.tasks:
            raise ValueError(f"task id already exists: {task_id}")
        refs = _validate_refs(evidence_refs)
        now = _now()
        task = Task(
            id=task_id,
            objective=require_boundary("objective", objective),
            scope=require_boundary("scope", scope),
            owner=require_boundary("owner", owner),
            stop_condition=require_boundary("stop_condition", stop_condition),
            evidence_refs=refs,
            created_at=now,
            updated_at=now,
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
        if not isinstance(to_state, str) or to_state not in Lifecycle.ALL:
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
        if not isinstance(status, str) or status not in EvidenceStatus.ALL:
            raise InvalidTransition(f"unknown evidence status: {status}")
        task = self._require_task(task_id)
        if (
            task.evidence_status == EvidenceStatus.CONFLICT
            and status != EvidenceStatus.CONFLICT
        ):
            raise InvalidTransition(
                "conflict is sticky; a rogue status cannot overwrite it"
            )
        new_refs = _validate_refs(evidence_refs)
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
        if record is not None and not isinstance(record, dict):
            raise ValueError("inheritance record must be a JSON object")
        record = record or {}
        for key in ("source_ref", "claim", "trust_class", "status"):
            value = record.get(key)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{key} must be a string")
        effects = record.get("effects")
        if effects is not None and (
            not isinstance(effects, list)
            or any(not isinstance(item, str) for item in effects)
        ):
            raise ValueError("effects must be a list of strings")
        refs = _validate_refs(record.get("evidence_refs"))
        decision = judge(record)
        accepted = decision["disposition"] == "ACCEPT"
        source_ref = record.get("source_ref")
        claim = record.get("claim")
        payload = {
            "task_id": task_id,
            "source_ref": source_ref if isinstance(source_ref, str) else "",
            "claim": claim if isinstance(claim, str) else "",
            "disposition": decision["disposition"],
            "reasons": decision["reasons"],
            "evidence_refs": refs,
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
        summary = _require_text("summary", summary)
        proposed_action = _require_text("proposed_action", proposed_action)
        refs = _validate_refs(evidence_refs)
        index = len(self.recommendations) + 1
        rec_id = f"rec-{index:04d}"
        while rec_id in self.recommendations:
            index += 1
            rec_id = f"rec-{index:04d}"
        rec = Recommendation(
            id=rec_id,
            task_id=task_id,
            summary=summary,
            proposed_action=proposed_action,
            evidence_refs=refs,
            submitted_by=APOLLYON_ACTOR,
            submitted_at=_now(),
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
        recommendation_id = validate_identifier(
            "recommendation id", recommendation_id
        )
        if not isinstance(decision, str) or decision not in {"approved", "rejected"}:
            raise ValueError("decision must be 'approved' or 'rejected'")
        if (
            not isinstance(decided_by, str)
            or not decided_by.strip()
            or decided_by.strip().lower() == APOLLYON_ACTOR
        ):
            raise AuthorityError(
                "review decisions require an operator label other than the "
                "engine's reserved name (a label check, not authenticated "
                "authority)"
            )
        if not isinstance(rationale, str):
            raise ValueError("rationale must be a string")
        refs = _validate_refs(evidence_refs)
        rec = self.recommendations.get(recommendation_id)
        if rec is None:
            raise ValueError(f"unknown recommendation: {recommendation_id}")
        if rec.is_decided:
            raise AuthorityError(
                f"recommendation {recommendation_id} already decided "
                f"({rec.decision}); decisions are append-only"
            )
        outcome = ReviewOutcome(
            recommendation_id=recommendation_id,
            decision=decision,
            decided_by=decided_by,
            rationale=rationale,
            evidence_refs=refs,
            decided_at="",
        )
        event = self.ledger.append(
            "review.recorded",
            {
                "recommendation_id": recommendation_id,
                "decision": decision,
                "decided_by": decided_by,
                "rationale": rationale,
                "evidence_refs": refs,
            },
        )
        outcome.decided_at = event.timestamp
        rec.decision = decision
        self.reviews.append(outcome)
        return outcome

    def _require_task(self, task_id: str) -> Task:
        validate_identifier("task id", task_id)
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id}")
        return task
