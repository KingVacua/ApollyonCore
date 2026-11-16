import tempfile
import unittest
from pathlib import Path

from apollyon.board import build_snapshot
from apollyon.models import EvidenceStatus, InvalidTransition
from apollyon.workflow import WorkflowEngine


class WitnessTests(unittest.TestCase):
    def test_unwitnessed_status_is_recorded_and_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = WorkflowEngine(str(Path(tmp) / "ledger.jsonl"))
            task = engine.create_task("o", "s", "Vacua", "stop")
            engine.set_evidence_status(task.id, EvidenceStatus.VERIFIED)
            self.assertEqual(engine.tasks[task.id].evidence_status, "verified")
            kinds = [event.kind for event in engine.ledger.events()]
            self.assertIn("status.unwitnessed", kinds)
            snap = build_snapshot(engine)
            row = snap["tasks"][0]
            self.assertEqual(row["witness"], "missing")

    def test_refs_keep_the_status_witnessed(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = WorkflowEngine(str(Path(tmp) / "ledger.jsonl"))
            task = engine.create_task("o", "s", "Vacua", "stop")
            engine.set_evidence_status(
                task.id, EvidenceStatus.VERIFIED, evidence_refs=["ref://a"]
            )
            kinds = [event.kind for event in engine.ledger.events()]
            self.assertNotIn("status.unwitnessed", kinds)
            self.assertEqual(build_snapshot(engine)["tasks"][0]["witness"], "ok")

    def test_conflict_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = WorkflowEngine(str(Path(tmp) / "ledger.jsonl"))
            task = engine.create_task("o", "s", "Vacua", "stop")
            engine.set_evidence_status(task.id, EvidenceStatus.CONFLICT)
            with self.assertRaises(InvalidTransition):
                engine.set_evidence_status(task.id, EvidenceStatus.DEPLOYED)
            self.assertEqual(engine.tasks[task.id].evidence_status, "conflict")

    def test_quarantine_does_not_change_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = WorkflowEngine(str(Path(tmp) / "ledger.jsonl"))
            task = engine.create_task("o", "s", "Vacua", "stop")
            decision = engine.ingest_inheritance(task.id, {"claim": "unsigned"})
            self.assertEqual(decision["disposition"], "QUARANTINE")
            self.assertEqual(engine.tasks[task.id].evidence_status, "proposed")
            self.assertEqual(build_snapshot(engine)["tasks"][0]["quarantine_count"], 1)
