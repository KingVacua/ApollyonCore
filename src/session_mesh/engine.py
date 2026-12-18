"""MCLL Session Mesh v0.1. Approved rule APR-MCLL-001. Not story canon."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

LOGICAL_SESSION = "LS-VACUA-001"
LEDGER_PATH = "data/session-mesh/LS-VACUA-001.json"
APPROVAL_ID = "APR-MCLL-001"
MAX_STATE_BYTES = 1024 * 1024
MAX_IDENTIFIER_LENGTH = 128
DEFAULT_HANDOFF_CREATED_AT = "1970-01-01T00:00:00+00:00"

WEIGHTS = {
    "conflict": 100,
    "canon": 80,
    "approved_rule": 70,
    "open_question": 50,
    "proposal": 20,
    "experiment": 10,
    "superseded": 0,
}
CANON_STATUSES = {"canon", "approved_rule"}
STATUSES = frozenset(WEIGHTS)
KINDS = frozenset(
    {
        "canon_fact",
        "rule",
        "handoff",
        "decision",
        "conflict",
        "asset",
        "scene",
        "prompt",
        "signal",
    }
)
REQUIRED_RECORD_FIELDS = frozenset(
    {"id", "kind", "status", "text", "source", "created_at", "session_id"}
)
OPTIONAL_RECORD_FIELDS = frozenset(
    {"depends_on", "supersedes", "approval_id", "hash"}
)
RECORD_FIELDS = REQUIRED_RECORD_FIELDS | OPTIONAL_RECORD_FIELDS
TOP_LEVEL_FIELDS = frozenset(
    {"logical_session", "ledger_path", "approval_id", "nodes", "records"}
)
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _prefixed(prefix: str, message: str) -> str:
    return f"{prefix}: {message}" if prefix else message


def _validate_identifier(name: str, value: Any, prefix: str = "") -> str:
    if not isinstance(value, str):
        raise ValueError(_prefixed(prefix, f"{name} must be a string"))
    if not value:
        raise ValueError(_prefixed(prefix, f"{name} cannot be empty"))
    if len(value) > MAX_IDENTIFIER_LENGTH:
        raise ValueError(
            _prefixed(
                prefix,
                f"{name} is too long (max {MAX_IDENTIFIER_LENGTH} characters)",
            )
        )
    if value in {".", ".."}:
        raise ValueError(_prefixed(prefix, f"{name} is not allowed: {value!r}"))
    if "/" in value or "\\" in value or "\x00" in value:
        raise ValueError(
            _prefixed(prefix, f"{name} contains a forbidden path character")
        )
    if not value.isascii():
        raise ValueError(_prefixed(prefix, f"{name} must be ASCII"))
    if not _IDENTIFIER_RE.match(value):
        raise ValueError(_prefixed(prefix, f"{name} contains unsupported characters"))
    return value


def _require_text(name: str, value: Any, prefix: str = "") -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            _prefixed(prefix, f"{name} is required and cannot be blank")
        )
    return value


def _check_safe_target(path: Path) -> None:
    try:
        if path.is_symlink():
            raise ValueError(f"{path}: refusing to follow symlink")
        if path.parent.is_symlink():
            raise ValueError(f"{path}: refusing to follow symlink in parent path")
    except ValueError as exc:
        if "refusing to follow symlink" in str(exc):
            raise
        raise ValueError(f"{path}: invalid path: {exc}") from exc
    except OSError as exc:
        raise ValueError(
            f"{path}: cannot access path: {exc.strerror or exc}"
        ) from exc
    if path.exists() and path.is_dir():
        raise ValueError(f"{path}: path is a directory")


def _read_text_limited(path: Path) -> str | None:
    _check_safe_target(path)
    if not path.exists():
        return None
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValueError(
            f"{path}: cannot read state file: {exc.strerror or exc}"
        ) from exc
    if size > MAX_STATE_BYTES:
        raise ValueError(
            f"{path}: state file is too large (limit {MAX_STATE_BYTES} bytes)"
        )
    if size == 0:
        raise ValueError(f"{path}: state file is empty")
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_STATE_BYTES + 1)
    except OSError as exc:
        raise ValueError(
            f"{path}: cannot read state file: {exc.strerror or exc}"
        ) from exc
    if len(data) > MAX_STATE_BYTES:
        raise ValueError(
            f"{path}: state file is too large (limit {MAX_STATE_BYTES} bytes)"
        )
    if not data.strip():
        raise ValueError(f"{path}: state file is empty")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: state file is not valid UTF-8: {exc}") from exc


def _write_temp_file(directory: Path, name: str, data: bytes) -> Path:
    fd, raw_path = tempfile.mkstemp(
        prefix=f".{name}.", suffix=".tmp", dir=str(directory)
    )
    tmp = Path(raw_path)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return tmp


def _atomic_write_text(path: Path, text: str) -> None:
    _check_safe_target(path)
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OSError(
            f"{parent}: cannot create state folder: {exc.strerror or exc}"
        ) from exc
    _check_safe_target(path)
    if path.exists() and not os.access(path, os.W_OK):
        raise PermissionError(f"{path}: file is read-only")
    mode = None
    try:
        if path.exists():
            mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        mode = None
    tmp: Path | None = None
    try:
        tmp = _write_temp_file(parent, path.name, text.encode("utf-8"))
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
        tmp = None
    except OSError as exc:
        raise OSError(f"{path}: cannot write state: {exc.strerror or exc}") from exc
    finally:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                pass


@dataclass
class Record:
    id: str
    kind: str
    status: str
    text: str
    source: str
    session_id: str
    created_at: str = ""
    depends_on: list[str] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    approval_id: str | None = None

    def to_dict(self) -> dict:
        data = asdict(self)
        data["hash"] = _hash(self.text)
        return data


def _validate_record(record: Any, prefix: str = "") -> None:
    if not isinstance(record, Record):
        raise ValueError(_prefixed(prefix, "record must be a Record"))
    _validate_identifier("record id", record.id, prefix)
    if not isinstance(record.kind, str) or record.kind not in KINDS:
        raise ValueError(_prefixed(prefix, f"unknown kind: {record.kind!r}"))
    if not isinstance(record.status, str) or record.status not in STATUSES:
        raise ValueError(_prefixed(prefix, f"unknown status: {record.status!r}"))
    _require_text("text", record.text, prefix)
    _require_text("source", record.source, prefix)
    _validate_identifier("session id", record.session_id, prefix)
    _require_text("created_at", record.created_at, prefix)
    for name, values in (
        ("depends_on", record.depends_on),
        ("supersedes", record.supersedes),
    ):
        if not isinstance(values, list):
            raise ValueError(
                _prefixed(prefix, f"{name} must be a list of strings")
            )
        for item in values:
            _validate_identifier(f"{name} id", item, prefix)
    if record.approval_id is not None:
        _validate_identifier("approval id", record.approval_id, prefix)
    if record.status in CANON_STATUSES and not record.approval_id:
        raise ValueError(
            _prefixed(prefix, "canon or approved_rule requires approval_id")
        )


def _record_from_dict(item: Any, path: Path, index: int) -> Record:
    prefix = f"{path}: record {index}"
    if not isinstance(item, dict):
        raise ValueError(f"{prefix}: expected a JSON object")
    missing = sorted(REQUIRED_RECORD_FIELDS - set(item))
    if missing:
        raise ValueError(f"{prefix}: missing field(s): {', '.join(missing)}")
    extra = sorted(set(item) - RECORD_FIELDS)
    if extra:
        raise ValueError(f"{prefix}: unknown field(s): {', '.join(extra)}")
    if "hash" in item and not isinstance(item["hash"], str):
        raise ValueError(f"{prefix}: field hash must be a string")
    record = Record(
        id=item["id"],
        kind=item["kind"],
        status=item["status"],
        text=item["text"],
        source=item["source"],
        session_id=item["session_id"],
        created_at=item["created_at"],
        depends_on=item.get("depends_on", []),
        supersedes=item.get("supersedes", []),
        approval_id=item.get("approval_id"),
    )
    _validate_record(record, prefix)
    return record


class SessionMesh:
    """One logical session. Windows are nodes. Ledger is the memory."""

    def __init__(self, path: str | Path = LEDGER_PATH):
        self.path = Path(path)
        self.records: list[Record] = []
        self.nodes: set[str] = set()
        if self.path.exists():
            self.load()

    def load(self) -> None:
        raw_text = _read_text_limited(self.path)
        if raw_text is None:
            raise ValueError(f"{self.path}: state file not found")
        try:
            raw = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{self.path}: invalid JSON: {exc.msg}") from exc
        if not isinstance(raw, dict):
            raise ValueError(f"{self.path}: expected a JSON object")
        extra = sorted(set(raw) - TOP_LEVEL_FIELDS)
        if extra:
            raise ValueError(
                f"{self.path}: unknown field(s): {', '.join(extra)}"
            )
        for key in ("nodes", "records"):
            if key not in raw:
                raise ValueError(f"{self.path}: missing field(s): {key}")
            if not isinstance(raw[key], list):
                raise ValueError(f"{self.path}: field {key} must be a list")
        for key in ("logical_session", "ledger_path", "approval_id"):
            if key in raw and not isinstance(raw[key], str):
                raise ValueError(f"{self.path}: field {key} must be a string")

        nodes: set[str] = set()
        for index, node in enumerate(raw["nodes"]):
            _validate_identifier("node id", node, f"{self.path}: node {index}")
            nodes.add(node)
        records: list[Record] = []
        seen: set[str] = set()
        for index, item in enumerate(raw["records"]):
            record = _record_from_dict(item, self.path, index)
            if record.id in seen:
                raise ValueError(f"{self.path}: duplicate id {record.id}")
            seen.add(record.id)
            records.append(record)
        self.nodes = nodes
        self.records = records

    def _serialize(self, nodes: set[str], records: list[Record]) -> str:
        node_list = list(nodes)
        for node in node_list:
            _validate_identifier("node id", node)
        seen: set[str] = set()
        for record in records:
            _validate_record(record)
            if record.id in seen:
                raise ValueError(f"duplicate id {record.id}")
            seen.add(record.id)
        payload = {
            "logical_session": LOGICAL_SESSION,
            "ledger_path": LEDGER_PATH,
            "approval_id": APPROVAL_ID,
            "nodes": sorted(node_list),
            "records": [r.to_dict() for r in records],
        }
        text = json.dumps(payload, indent=2)
        if len(text.encode("utf-8")) > MAX_STATE_BYTES:
            raise ValueError(
                f"{self.path}: state file is too large "
                f"(limit {MAX_STATE_BYTES} bytes)"
            )
        return text

    def save(self) -> None:
        text = self._serialize(self.nodes, self.records)
        _atomic_write_text(self.path, text)

    def join(self, session_id: str) -> str:
        _validate_identifier("session id", session_id)
        candidate_nodes = set(self.nodes)
        candidate_nodes.add(session_id)
        text = self._serialize(candidate_nodes, self.records)
        _atomic_write_text(self.path, text)
        self.nodes = candidate_nodes
        return LOGICAL_SESSION

    def append(self, record: Record) -> Record:
        _validate_record(record)
        if any(r.id == record.id for r in self.records):
            raise ValueError(f"duplicate id {record.id}")
        candidate_records = [*self.records, record]
        candidate_nodes = set(self.nodes)
        candidate_nodes.add(record.session_id)
        text = self._serialize(candidate_nodes, candidate_records)
        _atomic_write_text(self.path, text)
        self.records = candidate_records
        self.nodes = candidate_nodes
        return record

    def conflicts(self) -> list[tuple[Record, Record]]:
        found = []
        superseded = {sid for r in self.records for sid in r.supersedes}
        live = [r for r in self.records if r.id not in superseded and r.status != "superseded"]
        for i, a in enumerate(live):
            for b in live[i + 1 :]:
                if a.kind == b.kind and a.text != b.text and set(a.depends_on) & set(b.depends_on):
                    found.append((a, b))
        return found

    def allocate(self, limit: int) -> list[Record]:
        """Rank memory. Never evict a unique unresolved conflict."""
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
            raise ValueError("limit must be a non-negative integer")
        superseded = {sid for r in self.records for sid in r.supersedes}
        unique_conflicts = [r for r in self.records if r.status == "conflict" and r.id not in superseded]
        ranked = sorted(
            self.records,
            key=lambda r: (WEIGHTS.get(r.status, 0), r.created_at),
            reverse=True,
        )
        kept: list[Record] = []
        seen_hash: set[str] = set()
        for r in unique_conflicts + ranked:
            if r in kept or r.id in superseded:
                continue
            if len(kept) >= limit and all(c in kept for c in unique_conflicts):
                break
            digest = _hash(r.text)
            if digest in seen_hash and r.status != "conflict":
                continue
            seen_hash.add(digest)
            kept.append(r)
        return kept

    def handoff(
        self,
        session_id: str,
        completed: str,
        next_actions: Iterable[str],
        created_at: str | None = None,
    ) -> Record:
        _validate_identifier("session id", session_id)
        _require_text("completed", completed)
        if next_actions is None or isinstance(
            next_actions, (str, bytes, dict, set, frozenset)
        ):
            raise ValueError("next_actions must be a list of strings")
        try:
            actions = list(next_actions)
        except TypeError as exc:
            raise ValueError("next_actions must be a list of strings") from exc
        for index, action in enumerate(actions):
            _require_text(f"next action {index}", action)
        text = json.dumps(
            {"completed": completed, "next": actions}, ensure_ascii=False
        )
        if created_at is None:
            created_at = (
                self.records[-1].created_at
                if self.records
                else DEFAULT_HANDOFF_CREATED_AT
            )
        else:
            _require_text("created_at", created_at)
        rec = Record(
            id=f"HO-{_hash(session_id + text)}",
            kind="handoff",
            status="proposal",
            text=text,
            source=session_id,
            session_id=session_id,
            created_at=created_at,
        )
        return self.append(rec)
