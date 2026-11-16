"""Worthy-inheritance gate.

A record is accepted only when its source, claim, and trust class are
present and it does not ask to execute or relax a boundary. Everything
else is quarantined. This does not authenticate an operator, open a
socket, or install SEEL.
"""
from __future__ import annotations

WORTHY_TRUST = frozenset({"owner_approved", "source_backed"})
FORBIDDEN_EFFECTS = frozenset({"execute", "relax_rule", "open_socket", "deploy"})


def judge(record: dict | None) -> dict:
    record = record or {}
    reasons: list[str] = []
    if not str(record.get("source_ref", "")).strip():
        reasons.append("missing source")
    if not str(record.get("claim", "")).strip():
        reasons.append("missing claim")
    if record.get("trust_class") not in WORTHY_TRUST:
        reasons.append("trust class is not worthy")
    effects = set(record.get("effects") or [])
    rogue = sorted(effects & FORBIDDEN_EFFECTS)
    if rogue:
        reasons.append("rogue effect: " + ", ".join(rogue))
    status = record.get("status")
    if status not in {None, "proposed", "reported", "uncertain", "conflict"}:
        reasons.append("rogue status")
    disposition = "QUARANTINE" if reasons else "ACCEPT"
    return {
        "disposition": disposition,
        "reasons": reasons,
        "executes": False,
        "socket_opened": False,
    }
