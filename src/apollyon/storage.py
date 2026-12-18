"""Append-only, hash-chained event ledger.

This is a local tamper-evident record, not tamper-proof evidence: an
operator with file access can rewrite history, and the chain only helps
detect accidental corruption or unrecorded edits. Independent host-level
enforcement (SEEL) remains a proposal, not an installed control.

A sidecar checkpoint records the chain head after each append. A later
load detects a shorter or rewritten chain if that sidecar remains.
Deleting the sidecar and the ledger together is not detectable here.

State files are read with a fixed size bound, checked for shape, refused
when they are symlinks, and replaced atomically. A failed write leaves
the old ledger and checkpoint whole.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

MAX_STATE_BYTES = 1024 * 1024
_CHECKPOINT_FIELDS = frozenset({"length", "head_seq", "head_hash", "note"})
_EVENT_FIELDS = frozenset(
    {"seq", "kind", "payload", "timestamp", "prev_hash", "event_hash"}
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _check_safe_target(path: Path) -> None:
    """Refuse symlinks and directories before any read or write."""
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
        raise ValueError(f"{path}: cannot access path: {exc.strerror or exc}") from exc
    if path.exists() and path.is_dir():
        raise ValueError(f"{path}: path is a directory")


def _check_writable(path: Path) -> None:
    if path.exists() and not os.access(path, os.W_OK):
        raise PermissionError(f"{path}: file is read-only")


def _read_text_limited(path: Path) -> str | None:
    """Read a state file up to MAX_STATE_BYTES, or return None if missing."""
    _check_safe_target(path)
    if not path.exists():
        return None
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValueError(f"{path}: cannot read state file: {exc.strerror or exc}") from exc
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
        raise ValueError(f"{path}: cannot read state file: {exc.strerror or exc}") from exc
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


def _replace_with_temp(target: Path, data: bytes) -> None:
    parent = target.parent
    mode = None
    try:
        if target.exists() and not target.is_symlink():
            mode = stat.S_IMODE(target.stat().st_mode)
    except OSError:
        mode = None
    tmp = _write_temp_file(parent, target.name, data)
    try:
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, target)
        tmp = None
    finally:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                pass


def atomic_write_text(path: str | Path, text: str) -> Path:
    """Write UTF-8 text through a same-folder temp file and atomic replace."""
    target = Path(path)
    _check_safe_target(target)
    parent = target.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OSError(
            f"{parent}: cannot create output folder: {exc.strerror or exc}"
        ) from exc
    _check_safe_target(target)
    _check_writable(target)
    data = text.encode("utf-8")
    try:
        _replace_with_temp(target, data)
    except OSError as exc:
        raise OSError(f"{target}: cannot write file: {exc.strerror or exc}") from exc
    return target


@dataclass
class Event:
    seq: int
    kind: str
    payload: dict[str, Any]
    timestamp: str
    prev_hash: str
    event_hash: str

    def to_line(self) -> str:
        return json.dumps(
            {
                "seq": self.seq,
                "kind": self.kind,
                "payload": self.payload,
                "timestamp": self.timestamp,
                "prev_hash": self.prev_hash,
                "event_hash": self.event_hash,
            },
            sort_keys=True,
        )


class Ledger:
    """JSONL append-only ledger with a SHA-256 hash chain."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._events: list[Event] = []
        self._load()

    @property
    def checkpoint_path(self) -> Path:
        return self.path.with_name(self.path.name + ".checkpoint.json")

    # -- construction ------------------------------------------------

    def _load(self) -> None:
        self._events = self._read_disk()

    def _read_disk(self) -> list[Event]:
        """Parse and verify the on-disk chain WITHOUT touching the cache."""
        events: list[Event] = []
        raw = _read_text_limited(self.path)
        if raw is not None:
            for lineno, line in enumerate(raw.splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                events.append(self._parse_line(line, lineno))
        self._verify_chain(events)
        self._verify_checkpoint(events)
        return events

    def _parse_line(self, line: str, lineno: int) -> Event:
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{self.path}: line {lineno}: invalid JSON: {exc.msg}"
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(
                f"{self.path}: line {lineno}: expected a JSON object"
            )
        missing = sorted(_EVENT_FIELDS - set(data))
        if missing:
            raise ValueError(
                f"{self.path}: line {lineno}: missing field(s): "
                + ", ".join(missing)
            )
        extra = sorted(set(data) - _EVENT_FIELDS)
        if extra:
            raise ValueError(
                f"{self.path}: line {lineno}: unknown field(s): "
                + ", ".join(extra)
            )
        if type(data["seq"]) is not int:
            raise ValueError(
                f"{self.path}: line {lineno}: field seq must be an integer"
            )
        if not isinstance(data["kind"], str) or not data["kind"].strip():
            raise ValueError(
                f"{self.path}: line {lineno}: field kind must be a non-empty string"
            )
        if not isinstance(data["payload"], dict):
            raise ValueError(
                f"{self.path}: line {lineno}: field payload must be a JSON object"
            )
        if not isinstance(data["timestamp"], str):
            raise ValueError(
                f"{self.path}: line {lineno}: field timestamp must be a string"
            )
        if not isinstance(data["prev_hash"], str):
            raise ValueError(
                f"{self.path}: line {lineno}: field prev_hash must be a string"
            )
        if not isinstance(data["event_hash"], str):
            raise ValueError(
                f"{self.path}: line {lineno}: field event_hash must be a string"
            )
        return Event(
            seq=data["seq"],
            kind=data["kind"],
            payload=data["payload"],
            timestamp=data["timestamp"],
            prev_hash=data["prev_hash"],
            event_hash=data["event_hash"],
        )

    def _verify_chain(self, events: list[Event]) -> None:
        prev = ""
        for i, event in enumerate(events):
            if event.seq != i:
                raise ValueError(
                    f"{self.path}: ledger sequence broken at event {event.seq} "
                    f"(expected {i}); file may be corrupt or edited"
                )
            if event.prev_hash != prev:
                raise ValueError(
                    f"{self.path}: ledger hash chain broken at event {event.seq}; "
                    "unrecorded modification detected"
                )
            expected = self._compute_hash(event)
            if event.event_hash != expected:
                raise ValueError(
                    f"{self.path}: ledger event {event.seq} hash mismatch; "
                    "unrecorded modification detected"
                )
            prev = event.event_hash

    def _read_checkpoint(self) -> dict[str, Any] | None:
        raw = _read_text_limited(self.checkpoint_path)
        if raw is None:
            return None
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{self.checkpoint_path}: invalid JSON: {exc.msg}"
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(
                f"{self.checkpoint_path}: expected a JSON object"
            )
        missing = sorted({"length", "head_seq", "head_hash"} - set(data))
        if missing:
            raise ValueError(
                f"{self.checkpoint_path}: missing field(s): "
                + ", ".join(missing)
            )
        extra = sorted(set(data) - _CHECKPOINT_FIELDS)
        if extra:
            raise ValueError(
                f"{self.checkpoint_path}: unknown field(s): "
                + ", ".join(extra)
            )
        if type(data["length"]) is not int or data["length"] < 0:
            raise ValueError(
                f"{self.checkpoint_path}: field length must be a non-negative integer"
            )
        if type(data["head_seq"]) is not int:
            raise ValueError(
                f"{self.checkpoint_path}: field head_seq must be an integer"
            )
        if not isinstance(data["head_hash"], str):
            raise ValueError(
                f"{self.checkpoint_path}: field head_hash must be a string"
            )
        if "note" in data and not isinstance(data["note"], str):
            raise ValueError(
                f"{self.checkpoint_path}: field note must be a string"
            )
        return data

    def _verify_checkpoint(self, events: list[Event]) -> None:
        checkpoint = self._read_checkpoint()
        if checkpoint is None:
            return
        head_hash = events[-1].event_hash if events else ""
        head_seq = events[-1].seq if events else -1
        if (
            checkpoint.get("length") != len(events)
            or checkpoint.get("head_hash") != head_hash
            or checkpoint.get("head_seq") != head_seq
        ):
            raise ValueError(
                f"{self.checkpoint_path}: ledger checkpoint does not match the "
                "chain; trailing deletion or rewrite detected"
            )

    def checkpoint_status(self) -> dict[str, Any]:
        checkpoint = self._read_checkpoint()
        if checkpoint is None:
            return {"present": False, "matches_loaded_chain": False}
        return {
            "present": True,
            "matches_loaded_chain": True,
            "length": checkpoint.get("length"),
            "head_seq": checkpoint.get("head_seq"),
            "head_hash": checkpoint.get("head_hash"),
        }

    def _checkpoint_text(self, event: Event) -> str:
        body = {
            "head_hash": event.event_hash,
            "head_seq": event.seq,
            "length": len(self._events) + 1,
            "note": "Local sidecar only. Not a SEEL anchor.",
        }
        return json.dumps(body, sort_keys=True) + "\n"

    def _write_checkpoint(self) -> None:
        if not self._events:
            return
        head = self._events[-1]
        atomic_write_text(
            self.checkpoint_path,
            json.dumps(
                {
                    "head_hash": head.event_hash,
                    "head_seq": head.seq,
                    "length": len(self._events),
                    "note": "Local sidecar only. Not a SEEL anchor.",
                },
                sort_keys=True,
            )
            + "\n",
        )

    @staticmethod
    def _compute_hash(event: Event) -> str:
        body = json.dumps(
            {
                "seq": event.seq,
                "kind": event.kind,
                "payload": event.payload,
                "timestamp": event.timestamp,
                "prev_hash": event.prev_hash,
            },
            sort_keys=True,
        )
        return _hash(body)

    # -- writes --------------------------------------------------------

    def _check_disk_agreement(self) -> None:
        """Raise if the on-disk ledger no longer matches the loaded cache.

        Truncation or external appends since load make further appends
        unsafe; the caller must build a fresh engine from the file.
        """
        disk = self._read_disk()
        cached_head = self._events[-1].event_hash if self._events else ""
        disk_head = disk[-1].event_hash if disk else ""
        if (len(self._events), cached_head) != (len(disk), disk_head):
            raise ValueError(
                "ledger changed on disk since load (truncated or externally "
                "appended); build a fresh engine from the file before "
                "further appends"
            )

    def _commit_append(self, ledger_text: str, checkpoint_text: str) -> None:
        parent = self.path.parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OSError(
                f"{parent}: cannot create state folder: {exc.strerror or exc}"
            ) from exc
        _check_safe_target(self.path)
        _check_safe_target(self.checkpoint_path)
        _check_writable(self.path)
        _check_writable(self.checkpoint_path)

        old_ledger: bytes | None = None
        if self.path.exists():
            try:
                old_ledger = self.path.read_bytes()
            except OSError as exc:
                raise OSError(
                    f"{self.path}: cannot read state before write: "
                    f"{exc.strerror or exc}"
                ) from exc
        ledger_tmp: Path | None = None
        checkpoint_tmp: Path | None = None
        try:
            ledger_tmp = _write_temp_file(
                parent, self.path.name, ledger_text.encode("utf-8")
            )
            checkpoint_tmp = _write_temp_file(
                parent, self.checkpoint_path.name, checkpoint_text.encode("utf-8")
            )
        except OSError as exc:
            for temp in (ledger_tmp, checkpoint_tmp):
                if temp is not None:
                    try:
                        temp.unlink()
                    except OSError:
                        pass
            raise OSError(
                f"{self.path}: cannot write state: {exc.strerror or exc}"
            ) from exc

        try:
            try:
                os.replace(ledger_tmp, self.path)
                ledger_tmp = None
            except OSError as exc:
                raise OSError(
                    f"{self.path}: cannot write ledger: {exc.strerror or exc}"
                ) from exc
            try:
                os.replace(checkpoint_tmp, self.checkpoint_path)
                checkpoint_tmp = None
            except OSError as exc:
                # Roll back the ledger so the pair stays consistent.
                try:
                    if old_ledger is None:
                        self.path.unlink(missing_ok=True)
                    else:
                        _replace_with_temp(self.path, old_ledger)
                except OSError as rollback_exc:
                    raise OSError(
                        f"{self.path}: checkpoint write failed and rollback "
                        f"failed: {rollback_exc.strerror or rollback_exc}"
                    ) from exc
                raise OSError(
                    f"{self.checkpoint_path}: cannot write checkpoint: "
                    f"{exc.strerror or exc}"
                ) from exc
        finally:
            for temp in (ledger_tmp, checkpoint_tmp):
                if temp is not None:
                    try:
                        temp.unlink()
                    except OSError:
                        pass

    def append(self, kind: str, payload: dict[str, Any]) -> Event:
        self._check_disk_agreement()
        if self._events:
            prev = self._events[-1].event_hash
            seq = self._events[-1].seq + 1
        else:
            prev = ""
            seq = 0
        event = Event(
            seq=seq,
            kind=kind,
            payload=payload,
            timestamp=_now(),
            prev_hash=prev,
            event_hash="",
        )
        event.event_hash = self._compute_hash(event)
        old_text = _read_text_limited(self.path) or ""
        if old_text and not old_text.endswith("\n"):
            old_text += "\n"
        new_text = old_text + event.to_line() + "\n"
        self._commit_append(new_text, self._checkpoint_text(event))
        self._events.append(event)
        return event

    # -- reads ---------------------------------------------------------

    def __iter__(self) -> Iterator[Event]:
        return iter(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def verify(self) -> bool:
        """Re-verify the on-disk chain without replacing cached state.

        Validates the disk chain into a temporary list and compares it to
        the loaded cache. Raises ValueError on tampering or on any on-disk
        change (including truncation or external appends) since this
        ledger was loaded. The cache is never replaced here, so a failed
        check fails again on every later attempt until a fresh engine is
        built from the file.
        """
        disk = self._read_disk()
        cached_head = self._events[-1].event_hash if self._events else ""
        disk_head = disk[-1].event_hash if disk else ""
        if (len(self._events), cached_head) != (len(disk), disk_head):
            raise ValueError(
                "ledger changed on disk since load (truncated or externally "
                "appended); build a fresh engine from the file before "
                "further appends"
            )
        return True

    def events(self) -> list[Event]:
        return list(self._events)
