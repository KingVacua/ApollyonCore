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
from datetime import datetime, timezone

MAX_IDENTIFIER_LENGTH = 128
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def require_boundary(name: str, value: str) -> str:
    """A task boundary must be a meaningful, non-blank string."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{name} is a required task boundary; it cannot be blank"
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
    if not _IDENTIFIER_RE.match(value):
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


@dataclass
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
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def touch(self) -> None:
        self.updated_at = _now()


@dataclass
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
    submitted_at: str = field(default_factory=_now)
    decision: str = "pending"  # pending | approved | rejected

    @property
    def is_decided(self) -> bool:
        return self.decision != "pending"


@dataclass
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
    decided_at: str = field(default_factory=_now)
