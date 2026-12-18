"""Worthy-inheritance gate.

A record is accepted only when its source, claim, and trust class are
present and it does not ask to execute or relax a boundary. Everything
else is quarantined. This does not authenticate an operator, open a
socket, or install SEEL.
"""
from __future__ import annotations

WORTHY_TRUST = frozenset({"owner_approved", "source_backed"})
FORBIDDEN_EFFECTS = frozenset({"execute", "relax_rule", "open_socket", "deploy"})
ALLOWED_FIELDS = frozenset(
    {"source_ref", "claim", "trust_class", "effects", "status", "evidence_refs"}
)
MAX_TEXT_LENGTH = 4096


def _check_text(name: str, value: object, *, allow_blank: bool = False) -> str:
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
    if not allow_blank and not value.strip():
        raise ValueError(f"{name} is required and cannot be blank")
    return value


def judge(record: dict | None) -> dict:
    if record is None:
        record = {}
    if not isinstance(record, dict):
        raise ValueError("record must be a JSON object")
    unknown = sorted(set(record) - ALLOWED_FIELDS, key=lambda key: str(key))
    if unknown:
        raise ValueError(
            "unknown field(s): " + ", ".join(str(key) for key in unknown)
        )

    reasons: list[str] = []
    source_ref = record.get("source_ref")
    claim = record.get("claim")
    trust_class = record.get("trust_class")
    if source_ref is not None:
        _check_text("source_ref", source_ref, allow_blank=True)
        if not source_ref.strip():
            reasons.append("missing source")
    else:
        reasons.append("missing source")
    if claim is not None:
        _check_text("claim", claim, allow_blank=True)
        if not claim.strip():
            reasons.append("missing claim")
    else:
        reasons.append("missing claim")

    if trust_class is not None:
        _check_text("trust_class", trust_class, allow_blank=True)
    if trust_class not in WORTHY_TRUST:
        reasons.append("trust class is not worthy")

    effects_value = record.get("effects")
    if effects_value is None:
        effects_list: list[str] = []
    else:
        if not isinstance(effects_value, list):
            raise ValueError("effects must be a list of strings")
        effects_list = []
        for item in effects_value:
            effects_list.append(_check_text("effects", item, allow_blank=False))
    effects = set(effects_list)
    rogue = sorted(effects & FORBIDDEN_EFFECTS)
    if rogue:
        reasons.append("rogue effect: " + ", ".join(rogue))

    status = record.get("status")
    if status is not None:
        _check_text("status", status, allow_blank=True)
        if status not in {
            None, "proposed", "reported", "uncertain", "conflict"
        }:
            reasons.append("rogue status")

    evidence_refs = record.get("evidence_refs")
    if evidence_refs is not None:
        if not isinstance(evidence_refs, list):
            raise ValueError("evidence_refs must be a list of strings")
        for item in evidence_refs:
            _check_text("evidence_refs", item, allow_blank=False)

    disposition = "QUARANTINE" if reasons else "ACCEPT"
    return {
        "disposition": disposition,
        "reasons": reasons,
        "executes": False,
        "socket_opened": False,
    }
