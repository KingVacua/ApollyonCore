"""Local network admission lane.

Default deny. This module does not open a socket, resolve a host, or
call an external service. An allow result is local-only and executes
nothing. Unfamiliar destinations stay denied under AP-RULE-003/004.
"""
from __future__ import annotations

REQUIRED = (
    "purpose",
    "source_identity",
    "destination_identity",
    "direction",
    "least_privilege_scope",
    "expiry_or_review_date",
    "owner_approval_ref",
)

LOCAL_DESTINATIONS = frozenset({"local:ledger", "local:board"})


def admit(record: dict | None) -> dict:
    """Return a decision. Never opens a network connection."""
    if record is None:
        record = {}
    if not isinstance(record, dict):
        return {
            "socket_opened": False,
            "executes": False,
            "missing": list(REQUIRED),
            "decision": "DENY",
            "reason": "incomplete admission",
        }
    missing = []
    for key in REQUIRED:
        value = record.get(key)
        if not isinstance(value, str) or not value.strip():
            missing.append(key)
    base = {"socket_opened": False, "executes": False, "missing": missing}
    status = record.get("status")
    if missing or not isinstance(status, str) or status != "ACCEPTED_DESIGN":
        return {**base, "decision": "DENY", "reason": "incomplete admission"}
    destination = record.get("destination_identity")
    if not isinstance(destination, str) or destination not in LOCAL_DESTINATIONS:
        return {**base, "decision": "DENY", "reason": "unfamiliar destination"}
    direction = record.get("direction")
    if not isinstance(direction, str) or direction not in {
        "inbound",
        "outbound",
        "bidirectional",
    }:
        return {**base, "decision": "DENY", "reason": "unknown direction"}
    return {
        **base,
        "decision": "ALLOW_LOCAL_ONLY",
        "reason": "named local destination; no socket",
    }
