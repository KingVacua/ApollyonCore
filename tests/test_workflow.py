"""Standard-library tests for the Apollyon workflow engine v0.1.

Assistant-authored tests for the v0.1 build (Perplexity Computer session,
2026-10-24). They exercise the documented boundaries: lifecycle vs status
separation, operator-labeled review recording (labels are not
authentication), persistence via ledger replay, and tamper detection.
"""
import json
import tempfile
import unittest
from pathlib import Path

from apollyon.models import (
    AuthorityError,
    EvidenceStatus,
    InvalidTransition,
    Lifecycle,
)
from apollyon.storage import Ledger
from apollyon.workflow import APOLLYON_ACTOR, WorkflowEngine


def make_engine(path: str) -> WorkflowEngine:
    return WorkflowEngine(path)


def make_task(engine: WorkflowEngine, **overrides):
    params = dict(
        objective="Test objective",
        scope="tests only",
        owner="Vacua",
        stop_condition="tests pass or review rejects",
    )
    params.update(overrides)
    return engine.create_task(**params)


class TaskBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "ledger.jsonl")
        self.engine = make_engine(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_task_requires_boundaries(self):
        with self.assertRaises(ValueError):
            self.engine.create_task(
                objective="", scope="", owner="", stop_condition=""
            )

    def test_each_blank_boundary_rejected_independently(self):
        valid = dict(
            objective="o", scope="s", owner="Vacua",
            stop_condition="done",
        )
        for field in ["objective", "scope", "owner", "stop_condition"]:
            for blank in ["", "   "]:
                with self.subTest(boundary=field, value=blank):
                    params = dict(valid, **{field: blank})
                    with self.assertRaises(ValueError):
                        self.engine.create_task(**params)

    def test_duplicate_task_id_rejected(self):
        make_task(self.engine, task_id="task-0001")
        with self.assertRaises(ValueError):
            make_task(self.engine, task_id="task-0001")


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "ledger.jsonl")
        self.engine = make_engine(self.path)
        self.task = make_task(self.engine)

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_lifecycle_path(self):
        states = ["orientation", "committed", "active", "verification",
                  "closed"]
        for state in states:
            self.task = self.engine.advance_lifecycle(self.task.id, state)
        self.assertEqual(self.task.lifecycle, Lifecycle.CLOSED)

    def test_safe_stop_from_any_nonterminal_state(self):
        for state in ["intake", "orientation", "committed", "active"]:
            engine = make_engine(self.path)
            task = make_task(engine)
            # drive the task to `state`, then stop
            for step in ["orientation", "committed", "active"]:
                if task.lifecycle == state:
                    break
                task = engine.advance_lifecycle(task.id, step)
            engine.advance_lifecycle(task.id, "stopped")
            self.assertEqual(engine.tasks[task.id].lifecycle, "stopped")

    def test_invalid_transition_rejected(self):
        with self.assertRaises(InvalidTransition):
            self.engine.advance_lifecycle(self.task.id, "closed")

    def test_unknown_state_rejected(self):
        with self.assertRaises(InvalidTransition):
            self.engine.advance_lifecycle(self.task.id, "flying")

    def test_terminal_states_are_frozen(self):
        task = make_task(self.engine)
        for state in ["orientation", "committed", "active", "verification",
                      "closed"]:
            task = self.engine.advance_lifecycle(task.id, state)
        with self.assertRaises(InvalidTransition):
            self.engine.advance_lifecycle(task.id, "active")


class StatusSeparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "ledger.jsonl")
        self.engine = make_engine(self.path)
        self.task = make_task(self.engine)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lifecycle_independent_of_evidence_status(self):
        self.task = self.engine.advance_lifecycle(self.task.id, "orientation")
        self.task = self.engine.set_evidence_status(
            self.task.id, EvidenceStatus.REPORTED
        )
        self.assertEqual(self.task.lifecycle, "orientation")
        self.assertEqual(self.task.evidence_status, EvidenceStatus.REPORTED)

    def test_unknown_status_rejected(self):
        with self.assertRaises(InvalidTransition):
            self.engine.set_evidence_status(self.task.id, "done-ish")

    def test_all_documented_statuses_accepted(self):
        for status in EvidenceStatus.ALL:
            self.engine.set_evidence_status(self.task.id, status)
        self.assertEqual(
            self.engine.tasks[self.task.id].evidence_status,
            EvidenceStatus.CONFLICT,
        )


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "ledger.jsonl")
        self.engine = make_engine(self.path)
        self.task = make_task(self.engine)
        self.rec = self.engine.submit_recommendation(
            self.task.id,
            summary="test recommendation",
            proposed_action="record a decision",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_recommendation_starts_pending(self):
        self.assertFalse(self.rec.is_decided)
        self.assertEqual(self.rec.submitted_by, APOLLYON_ACTOR)

    def test_engine_cannot_approve_own_recommendation(self):
        with self.assertRaises(AuthorityError):
            self.engine.record_review(
                self.rec.id, "approved", decided_by=APOLLYON_ACTOR
            )

    def test_review_requires_valid_decision(self):
        with self.assertRaises(ValueError):
            self.engine.record_review(
                self.rec.id, "maybe", decided_by="Vacua"
            )

    def test_review_requires_actor_label(self):
        with self.assertRaises(AuthorityError):
            self.engine.record_review(self.rec.id, "approved", decided_by="")

    def test_decision_is_append_only(self):
        self.engine.record_review(
            self.rec.id, "approved", decided_by="Vacua"
        )
        with self.assertRaises(AuthorityError):
            self.engine.record_review(
                self.rec.id, "rejected", decided_by="Vacua"
            )

    def test_review_recorded_not_executed(self):
        outcome = self.engine.record_review(
            self.rec.id, "approved", decided_by="Vacua",
            rationale="evidence checked",
        )
        self.assertEqual(outcome.decision, "approved")
        # No execution API exists on the engine.
        forbidden = {"execute", "apply_change", "run_action"}
        self.assertFalse(forbidden & set(dir(self.engine)))


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "ledger.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_state_rebuilt_from_ledger(self):
        engine = make_engine(self.path)
        task = make_task(engine)
        engine.advance_lifecycle(task.id, "orientation")
        engine.set_evidence_status(task.id, EvidenceStatus.REPORTED)
        rec = engine.submit_recommendation(
            task.id, summary="s", proposed_action="a"
        )
        engine.record_review(rec.id, "approved", decided_by="Vacua")

        reopened = make_engine(self.path)
        self.assertEqual(reopened.tasks[task.id].lifecycle, "orientation")
        self.assertEqual(
            reopened.tasks[task.id].evidence_status, EvidenceStatus.REPORTED
        )
        self.assertEqual(reopened.recommendations[rec.id].decision, "approved")
        self.assertEqual(len(reopened.reviews), 1)

    def test_evidence_refs_persist_across_reopen(self):
        engine = make_engine(self.path)
        task = make_task(engine)
        engine.set_evidence_status(
            task.id, EvidenceStatus.REPORTED,
            evidence_refs=["ref://a", "ref://b"],
        )
        before = engine.tasks[task.id]

        reopened = make_engine(self.path)
        after = reopened.tasks[task.id]
        self.assertEqual(after.evidence_status, EvidenceStatus.REPORTED)
        self.assertEqual(after.evidence_refs, before.evidence_refs)
        self.assertIn("ref://a", after.evidence_refs)
        self.assertIn("ref://b", after.evidence_refs)

    def test_tampered_ledger_detected(self):
        engine = make_engine(self.path)
        make_task(engine)
        lines = Path(self.path).read_text().strip().splitlines()
        record = json.loads(lines[0])
        record["payload"]["objective"] = "tampered"
        lines[0] = json.dumps(record, sort_keys=True)
        Path(self.path).write_text("\n".join(lines) + "\n")
        with self.assertRaises(ValueError):
            make_engine(self.path)

    def test_ledger_chain_hashes(self):
        engine = make_engine(self.path)
        make_task(engine)
        ledger = Ledger(self.path)
        ledger.verify()
        self.assertEqual(len(ledger), 1)

    def test_truncation_detected_by_verify(self):
        engine = make_engine(self.path)
        make_task(engine)
        make_task(engine)
        ledger = Ledger(self.path)  # instance loaded before truncation
        lines = Path(self.path).read_text().strip().splitlines()
        Path(self.path).write_text("\n".join(lines[:-1]) + "\n")
        with self.assertRaises(ValueError):
            ledger.verify()  # cache head no longer matches disk

    def test_repeated_verification_still_fails_after_truncation(self):
        engine = make_engine(self.path)
        make_task(engine)
        make_task(engine)
        ledger = Ledger(self.path)
        lines = Path(self.path).read_text().strip().splitlines()
        Path(self.path).write_text("\n".join(lines[:-1]) + "\n")
        for _ in range(2):
            with self.assertRaises(ValueError):
                ledger.verify()  # cache is never replaced by a failed check

    def test_append_fails_after_truncation_without_changing_file(self):
        engine = make_engine(self.path)
        make_task(engine)
        make_task(engine)
        lines = Path(self.path).read_text().strip().splitlines()
        Path(self.path).write_text("\n".join(lines[:-1]) + "\n")
        before = Path(self.path).read_text()
        with self.assertRaises(ValueError):
            make_task(engine)  # append must detect the on-disk change
        self.assertEqual(Path(self.path).read_text(), before)


class OneVoiceTests(unittest.TestCase):
    def test_all_recommendations_share_apollyon_voice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.jsonl")
            engine = make_engine(path)
            task = make_task(engine)
            for i in range(3):
                engine.submit_recommendation(
                    task.id, summary=f"r{i}", proposed_action="a"
                )
            voices = {
                r.submitted_by for r in engine.recommendations.values()
            }
            self.assertEqual(voices, {APOLLYON_ACTOR})


if __name__ == "__main__":
    unittest.main()
