"""Data models: tasks, recommendations, review outcomes.

Design rules (see docs/scope.md):
- Lifecycle (work state) is distinct from evidence status (how much a claim
  is verified). Neither substitutes for the other.
- An actor name is a label, not authentication. The engine records who
  acted; it does not verify who they are.
- Recommendations carry no execution capability. Approval records a human
  decision; it does not run anything.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_IDENTIFIER_LENGTH = 128
MAX_TEXT_LENGTH = 4096
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_MISSING = object()


def _check_text(
    name: str,
    value: object,
    *,
    allow_empty: bool = False,
    blank_message: str | None = None,
) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    if len(value) > MAX_TEXT_LENGTH:
        raise ValueError(
            f"{name} is too long (max {MAX_TEXT_LENGTH} characters)"
        )
    if not value.isascii() or any(
        ord(char) < 32 or ord(char) == 127 for char in value
    ):
        raise ValueError(f"{name} contains unsupported characters")
    if not allow_empty and not value.strip():
        raise ValueError(
            blank_message or f"{name} is required and cannot be blank"
        )
    return value


def _validate_timestamp(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    if len(value) > MAX_TEXT_LENGTH:
        raise ValueError(
            f"{name} is too long (max {MAX_TEXT_LENGTH} characters)"
        )
    if value and (
        not value.isascii()
        or any(
            ord(char) < 32 or ord(char) == 127 or char.isspace()
            for char in value
        )
    ):
        raise ValueError(f"{name} contains unsupported characters")
    return value


def _validate_refs(name: str, value: object) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list of strings")
    refs: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"{name} must be a list of strings")
        _check_text(name, item, allow_empty=False)
        refs.append(item)
    return refs


def _reject_unknown(kwargs: dict) -> None:
    if kwargs:
        names = ", ".join(sorted(kwargs))
        raise ValueError(f"unknown field(s): {names}")


def _require_present(names: tuple[str, ...], values: dict) -> None:
    missing = [name for name in names if values[name] is _MISSING]
    if missing:
        raise ValueError("missing required field(s): " + ", ".join(missing))


def require_boundary(name: str, value: str) -> str:
    """A task boundary must be a meaningful, non-blank string."""
    _check_text(
        name,
        value,
        allow_empty=False,
        blank_message=f"{name} is a required task boundary; it cannot be blank",
    )
    return value.strip()


def validate_identifier(name: str, value: object) -> str:
    """Refuse unsafe ids before they reach a path or lookup."""
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    if not value:
        raise ValueError(f"{name} cannot be empty")
    if len(value) > MAX_IDENTIFIER_LENGTH:
        raise ValueError(
            f"{name} is too long (max {MAX_IDENTIFIER_LENGTH} characters)"
        )
    if value in {".", ".."}:
        raise ValueError(f"{name} is not allowed: {value!r}")
    if "/" in value or "\\" in value or "\x00" in value:
        raise ValueError(f"{name} contains a forbidden path character")
    if not value.isascii():
        raise ValueError(f"{name} must be ASCII")
    if not _IDENTIFIER_RE.fullmatch(value):
        raise ValueError(f"{name} contains unsupported characters")
    return value


class Lifecycle:
    """Workflow lifecycle states and allowed transitions.

    Terminal states: closed, stopped. Any non-terminal state may transition
    to stopped (safe stop). Reopening a stopped task is out of scope for
    v0.1 and must go through a new governed task.
    """

    INTAKE = "intake"
    ORIENTATION = "orientation"
    COMMITTED = "committed"
    ACTIVE = "active"
    VERIFICATION = "verification"
    MAINTENANCE = "maintenance"
    CLOSED = "closed"
    STOPPED = "stopped"

    ALL = (
        INTAKE, ORIENTATION, COMMITTED, ACTIVE, VERIFICATION,
        MAINTENANCE, CLOSED, STOPPED,
    )
    TERMINAL = frozenset({CLOSED, STOPPED})

    TRANSITIONS = {
        INTAKE: frozenset({ORIENTATION, STOPPED}),
        ORIENTATION: frozenset({COMMITTED, STOPPED}),
        COMMITTED: frozenset({ACTIVE, STOPPED}),
        ACTIVE: frozenset({VERIFICATION, STOPPED}),
        VERIFICATION: frozenset({ACTIVE, MAINTENANCE, CLOSED, STOPPED}),
        MAINTENANCE: frozenset({VERIFICATION, CLOSED, STOPPED}),
        CLOSED: frozenset(),
        STOPPED: frozenset(),
    }


class EvidenceStatus:
    """Readiness of a claim — separate from lifecycle state.

    These are *assigned* status claims recorded in the ledger, not
    outcomes this engine independently verifies. 'verified' and
    'deployed' mean an operator recorded that a test or review claimed
    so; the engine does not check.

    proposed    design or intent only, nothing built
    reported    an assistant/worker reported the work done (unverified)
    verified    an operator recorded that a test or review demonstrated it
    deployed    an operator recorded that it is installed in a live environment
    uncertain   evidence is incomplete or contradictory
    conflict    evidence disagrees; route to correction, do not promote
    """

    PROPOSED = "proposed"
    REPORTED = "reported"
    VERIFIED = "verified"
    DEPLOYED = "deployed"
    UNCERTAIN = "uncertain"
    CONFLICT = "conflict"

    ALL = (PROPOSED, REPORTED, VERIFIED, DEPLOYED, UNCERTAIN, CONFLICT)


class InvalidTransition(Exception):
    """A lifecycle transition or status assignment is not allowed."""


class AuthorityError(Exception):
    """An action requires a role the actor does not hold."""


@dataclass(init=False)
class Task:
    """A unit of governed work with explicit boundaries."""

    id: str
    objective: str
    scope: str
    owner: str
    stop_condition: str
    lifecycle: str = Lifecycle.INTAKE
    evidence_status: str = EvidenceStatus.PROPOSED
    evidence_refs: list[str] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""

    def __init__(
        self,
        id: object = _MISSING,
        objective: object = _MISSING,
        scope: object = _MISSING,
        owner: object = _MISSING,
        stop_condition: object = _MISSING,
        lifecycle: object = Lifecycle.INTAKE,
        evidence_status: object = EvidenceStatus.PROPOSED,
        evidence_refs: object = _MISSING,
        created_at: object = "",
        updated_at: object = "",
        **unknown: object,
    ) -> None:
        _reject_unknown(unknown)
        _require_present(
            ("id", "objective", "scope", "owner", "stop_condition"),
            {
                "id": id,
                "objective": objective,
                "scope": scope,
                "owner": owner,
                "stop_condition": stop_condition,
            },
        )
        self.id = validate_identifier("id", id)
        self.objective = require_boundary("objective", objective)
        self.scope = require_boundary("scope", scope)
        self.owner = require_boundary("owner", owner)
        self.stop_condition = require_boundary("stop_condition", stop_condition)
        if not isinstance(lifecycle, str) or lifecycle not in Lifecycle.ALL:
            raise ValueError(f"lifecycle is not a known state: {lifecycle!r}")
        if not isinstance(evidence_status, str) or evidence_status not in EvidenceStatus.ALL:
            raise ValueError(
                f"evidence_status is not a known status: {evidence_status!r}"
            )
        self.lifecycle = lifecycle
        self.evidence_status = evidence_status
        refs = [] if evidence_refs is _MISSING else evidence_refs
        self.evidence_refs = _validate_refs("evidence_refs", refs)
        self.created_at = _validate_timestamp("created_at", created_at)
        self.updated_at = _validate_timestamp("updated_at", updated_at)

    def touch(self, timestamp: str | None = None) -> None:
        if timestamp is None:
            timestamp = self.updated_at or self.created_at
        self.updated_at = _validate_timestamp("updated_at", timestamp)


@dataclass(init=False)
class Recommendation:
    """Apollyon's proposal for operator review. Carries no execution power.

    All recommendations are issued under the single outward voice
    'apollyon'. The engine cannot set a decision on its own submissions;
    review recording is operator-labeled and unauthenticated.
    """

    id: str
    task_id: str
    summary: str
    proposed_action: str
    evidence_refs: list[str]
    submitted_by: str = "apollyon"
    submitted_at: str = ""
    decision: str = "pending"  # pending | approved | rejected

    def __init__(
        self,
        id: object = _MISSING,
        task_id: object = _MISSING,
        summary: object = _MISSING,
        proposed_action: object = _MISSING,
        evidence_refs: object = _MISSING,
        submitted_by: object = "apollyon",
        submitted_at: object = "",
        decision: object = "pending",
        **unknown: object,
    ) -> None:
        _reject_unknown(unknown)
        _require_present(
            ("id", "task_id", "summary", "proposed_action", "evidence_refs"),
            {
                "id": id,
                "task_id": task_id,
                "summary": summary,
                "proposed_action": proposed_action,
                "evidence_refs": evidence_refs,
            },
        )
        self.id = validate_identifier("id", id)
        self.task_id = validate_identifier("task_id", task_id)
        self.summary = _check_text("summary", summary)
        self.proposed_action = _check_text("proposed_action", proposed_action)
        self.evidence_refs = _validate_refs("evidence_refs", evidence_refs)
        self.submitted_by = _check_text("submitted_by", submitted_by)
        self.submitted_at = _validate_timestamp("submitted_at", submitted_at)
        if not isinstance(decision, str) or decision not in {
            "pending",
            "approved",
            "rejected",
        }:
            raise ValueError(
                "decision must be one of: pending, approved, rejected"
            )
        self.decision = decision

    @property
    def is_decided(self) -> bool:
        return self.decision != "pending"


@dataclass(init=False)
class ReviewOutcome:
    """Record of an operator-labeled review decision on a recommendation.

    The decided_by label is recorded, not authenticated. This engine
    blocks its own reserved actor name; it cannot establish that any
    reviewer is human. Recording an approval is a ledger entry only. It
    never triggers execution — there is no execution path in this
    package.
    """

    recommendation_id: str
    decision: str  # approved | rejected
    decided_by: str  # human operator label
    rationale: str
    evidence_refs: list[str] = field(default_factory=list)
    decided_at: str = ""

    def __init__(
        self,
        recommendation_id: object = _MISSING,
        decision: object = _MISSING,
        decided_by: object = _MISSING,
        rationale: object = _MISSING,
        evidence_refs: object = _MISSING,
        decided_at: object = "",
        **unknown: object,
    ) -> None:
        _reject_unknown(unknown)
        _require_present(
            ("recommendation_id", "decision", "decided_by", "rationale"),
            {
                "recommendation_id": recommendation_id,
                "decision": decision,
                "decided_by": decided_by,
                "rationale": rationale,
            },
        )
        self.recommendation_id = validate_identifier(
            "recommendation_id", recommendation_id
        )
        if not isinstance(decision, str) or decision not in {
            "approved",
            "rejected",
        }:
            raise ValueError("decision must be 'approved' or 'rejected'")
        self.decision = decision
        self.decided_by = _check_text("decided_by", decided_by)
        self.rationale = _check_text("rationale", rationale, allow_empty=True)
        refs = [] if evidence_refs is _MISSING else evidence_refs
        self.evidence_refs = _validate_refs("evidence_refs", refs)
        self.decided_at = _validate_timestamp("decided_at", decided_at)
