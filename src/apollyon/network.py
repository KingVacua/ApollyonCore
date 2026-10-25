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
    record = record or {}
    missing = [key for key in REQUIRED if not str(record.get(key, "")).strip()]
    base = {"socket_opened": False, "executes": False, "missing": missing}
    if missing or record.get("status") != "ACCEPTED_DESIGN":
        return {**base, "decision": "DENY", "reason": "incomplete admission"}
    if record.get("destination_identity") not in LOCAL_DESTINATIONS:
        return {**base, "decision": "DENY", "reason": "unfamiliar destination"}
    if record.get("direction") not in {"inbound", "outbound", "bidirectional"}:
        return {**base, "decision": "DENY", "reason": "unknown direction"}
    return {
        **base,
        "decision": "ALLOW_LOCAL_ONLY",
        "reason": "named local destination; no socket",
    }
