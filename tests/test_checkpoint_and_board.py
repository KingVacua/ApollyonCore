import tempfile
import unittest
from pathlib import Path

from apollyon.board import build_snapshot
from apollyon.models import EvidenceStatus, InvalidTransition
from apollyon.storage import Ledger
from apollyon.workflow import WorkflowEngine


class CheckpointTests(unittest.TestCase):
    def test_fresh_load_detects_trailing_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            engine = WorkflowEngine(str(path))
            engine.create_task("o", "s", "Vacua", "stop")
            engine.create_task("o2", "s", "Vacua", "stop")
            lines = path.read_text().splitlines()
            path.write_text("\n".join(lines[:-1]) + "\n")
            with self.assertRaises(ValueError):
                Ledger(path)


class ConflictTests(unittest.TestCase):
    def test_conflict_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = WorkflowEngine(str(Path(tmp) / "ledger.jsonl"))
            task = engine.create_task("o", "s", "Vacua", "stop")
            engine.set_evidence_status(task.id, EvidenceStatus.CONFLICT)
            with self.assertRaises(InvalidTransition):
                engine.set_evidence_status(task.id, EvidenceStatus.VERIFIED)
            self.assertEqual(engine.tasks[task.id].evidence_status, "conflict")


class BoardTests(unittest.TestCase):
    def test_snapshot_is_unbound(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = WorkflowEngine(str(Path(tmp) / "ledger.jsonl"))
            engine.create_task("o", "s", "Vacua", "stop")
            snap = build_snapshot(engine)
            self.assertEqual(snap["binding"], "UNBOUND")
            self.assertEqual(snap["artifact_status"], "NOT_FOUND")
            self.assertFalse(snap["executes"])
            self.assertEqual(len(snap["proposed"]["kernels"]), 10)
