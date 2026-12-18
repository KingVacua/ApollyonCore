"""Adversarial tests for state files, identifiers, writes, workflow rules, and CLI."""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apollyon.board import build_snapshot, write_snapshot
from apollyon.cli import main
from apollyon.models import AuthorityError, EvidenceStatus, InvalidTransition
from apollyon.storage import MAX_STATE_BYTES, Event, Ledger
from apollyon.workflow import APOLLYON_ACTOR, WorkflowEngine


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


def plain_error(test: unittest.TestCase, stderr: str) -> str:
    lines = [line for line in stderr.splitlines() if line.strip()]
    test.assertEqual(len(lines), 1, stderr)
    test.assertTrue(lines[0].startswith("error:"), lines[0])
    test.assertNotIn("Traceback", stderr)
    test.assertNotIn("usage:", stderr.lower())
    return lines[0]


def make_engine(path: Path) -> WorkflowEngine:
    return WorkflowEngine(str(path))


def create_task(engine: WorkflowEngine, **overrides):
    params = dict(
        objective="objective",
        scope="scope",
        owner="Vacua",
        stop_condition="stop",
    )
    params.update(overrides)
    return engine.create_task(**params)


def valid_line(path: Path) -> str:
    engine = make_engine(path)
    create_task(engine)
    return path.read_text(encoding="utf-8").splitlines()[0]


class StateFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_ledger_starts_fresh_and_reads_do_not_create_folder(self):
        nested = self.root / "missing" / "ledger.jsonl"
        engine = make_engine(nested)
        self.assertFalse(nested.exists())
        self.assertFalse(nested.parent.exists())
        create_task(engine)
        self.assertTrue(nested.exists())

        read_root = self.root / "read-missing"
        read_path = read_root / "ledger.jsonl"
        code, out, err = run_cli(
            ["--ledger", str(read_path), "task", "show", "task-0001"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        plain_error(self, err)
        self.assertFalse(read_root.exists())

        code, out, err = run_cli(["--ledger", str(read_path), "ledger"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        plain_error(self, err)
        self.assertFalse(read_root.exists())

    def test_empty_ledger_is_plain_error_and_unchanged(self):
        path = self.root / "ledger.jsonl"
        path.write_bytes(b"")
        with self.assertRaises(ValueError) as caught:
            Ledger(path)
        self.assertIn(str(path), str(caught.exception))
        self.assertIn("empty", str(caught.exception).lower())
        code, out, err = run_cli(["--ledger", str(path), "ledger"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        plain_error(self, err)
        self.assertEqual(path.read_bytes(), b"")

        code, out, err = run_cli(
            [
                "--ledger", str(path), "task", "create",
                "--objective", "o", "--scope", "s", "--owner", "Vacua",
                "--stop", "done",
            ]
        )
        self.assertEqual(code, 1)
        plain_error(self, err)
        self.assertEqual(path.read_bytes(), b"")

    def test_corrupt_and_truncated_json_are_plain_errors(self):
        good = valid_line(self.root / "seed.jsonl")
        cases = [
            "{not json\n",
            good + '{"seq": 1, "kind":',
            good + "not-json\n",
        ]
        for index, content in enumerate(cases):
            with self.subTest(case=index):
                path = self.root / f"corrupt-{index}.jsonl"
                path.write_text(content, encoding="utf-8")
                before = path.read_bytes()
                with self.assertRaises(ValueError) as caught:
                    Ledger(path)
                self.assertIn(str(path), str(caught.exception))
                code, out, err = run_cli(["--ledger", str(path), "ledger"])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                plain_error(self, err)
                self.assertEqual(path.read_bytes(), before)

    def test_wrong_shape_ledger_lines_are_refused(self):
        good = valid_line(self.root / "seed.jsonl")
        base = json.loads(good)
        cases = {
            "list": "[]\n",
            "empty-object": "{}\n",
            "seq-string": json.dumps({**base, "seq": "0"}) + "\n",
            "payload-list": json.dumps({**base, "payload": []}) + "\n",
            "missing-payload": json.dumps(
                {k: v for k, v in base.items() if k != "payload"}
            ) + "\n",
            "extra-field": json.dumps({**base, "extra": 1}) + "\n",
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                path = self.root / f"shape-{name}.jsonl"
                path.write_text(content, encoding="utf-8")
                before = path.read_bytes()
                with self.assertRaises(ValueError) as caught:
                    Ledger(path)
                self.assertIn(str(path), str(caught.exception))
                code, out, err = run_cli(["--ledger", str(path), "ledger"])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                plain_error(self, err)
                self.assertEqual(path.read_bytes(), before)

    def test_very_large_state_file_refused_without_rewrite(self):
        path = self.root / "large.jsonl"
        path.write_bytes(b"x" * (MAX_STATE_BYTES + 1))
        before = path.read_bytes()
        with self.assertRaises(ValueError) as caught:
            Ledger(path)
        self.assertIn(str(path), str(caught.exception))
        self.assertIn("large", str(caught.exception).lower())
        code, out, err = run_cli(["--ledger", str(path), "ledger"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        plain_error(self, err)
        self.assertEqual(path.read_bytes(), before)

    def test_checkpoint_empty_corrupt_wrong_shape_and_large_refused(self):
        cases = {
            "empty": "",
            "corrupt": "{bad",
            "list": "[]",
            "wrong-type": '{"length": "1", "head_seq": 0, "head_hash": "x"}',
            "missing": '{"length": 1}',
            "large": "x" * (MAX_STATE_BYTES + 1),
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                path = self.root / f"cp-{name}.jsonl"
                engine = make_engine(path)
                create_task(engine)
                checkpoint = Path(str(path) + ".checkpoint.json")
                checkpoint.write_text(content, encoding="utf-8")
                ledger_before = path.read_bytes()
                checkpoint_before = checkpoint.read_bytes()
                with self.assertRaises(ValueError) as caught:
                    Ledger(path)
                self.assertIn(str(checkpoint), str(caught.exception))
                code, out, err = run_cli(["--ledger", str(path), "ledger"])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                plain_error(self, err)
                self.assertEqual(path.read_bytes(), ledger_before)
                self.assertEqual(checkpoint.read_bytes(), checkpoint_before)

    def test_corrupt_entry_does_not_wipe_valid_entries(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        create_task(engine, objective="first")
        create_task(engine, objective="second")
        valid_bytes = path.read_bytes()
        path.write_bytes(valid_bytes + b"{broken\n")
        with self.assertRaises(ValueError):
            Ledger(path)
        code, out, err = run_cli(
            [
                "--ledger", str(path), "task", "create",
                "--objective", "third", "--scope", "s", "--owner", "Vacua",
                "--stop", "done",
            ]
        )
        self.assertEqual(code, 1)
        plain_error(self, err)
        self.assertTrue(path.read_bytes().startswith(valid_bytes))
        self.assertEqual(path.read_bytes().count(b"task.created"), 2)

    def test_corrupt_workflow_entry_with_valid_hash_refused_without_rewrite(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        create_task(engine)
        ledger = Ledger(path)
        prev = ledger.events()[-1].event_hash
        bad = Event(
            seq=1,
            kind="task.created",
            payload={"id": "task-0002"},
            timestamp="2026-01-01T00:00:00+00:00",
            prev_hash=prev,
            event_hash="",
        )
        bad.event_hash = Ledger._compute_hash(bad)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(bad.to_line() + "\n")
        checkpoint = Path(str(path) + ".checkpoint.json")
        checkpoint.write_text(
            json.dumps(
                {
                    "head_hash": bad.event_hash,
                    "head_seq": 1,
                    "length": 2,
                    "note": "Local sidecar only. Not a SEEL anchor.",
                },
                sort_keys=True,
            ) + "\n",
            encoding="utf-8",
        )
        before = path.read_bytes()
        with self.assertRaises(ValueError) as caught:
            make_engine(path)
        self.assertIn(str(path), str(caught.exception))
        code, out, err = run_cli(["--ledger", str(path), "ledger"])
        self.assertEqual(code, 1)
        plain_error(self, err)
        self.assertEqual(path.read_bytes(), before)
        self.assertIn(b"task-0001", before)

    def test_read_commands_never_write_any_file(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        task = create_task(engine)
        rec = engine.submit_recommendation(task.id, summary="s", proposed_action="a")
        engine.record_review(rec.id, "approved", decided_by="Vacua")
        files_before = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*") if p.is_file()
        }
        for argv in (
            ["--ledger", str(path), "task", "show", task.id],
            ["--ledger", str(path), "ledger"],
            ["--ledger", str(path), "ledger", "--verify"],
        ):
            code, out, err = run_cli(argv)
            self.assertEqual(code, 0, err)
            self.assertEqual(err, "")
        files_after = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*") if p.is_file()
        }
        self.assertEqual(files_after, files_before)


class WriteSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_board_snapshot_write_is_atomic_deterministic_and_reloadable(self):
        engine = make_engine(self.root / "ledger.jsonl")
        create_task(engine)
        target = self.root / "out" / "snapshot.json"
        self.assertEqual(write_snapshot(engine, str(target)), str(target))
        first = target.read_bytes()
        write_snapshot(engine, str(target))
        self.assertEqual(target.read_bytes(), first)
        data = json.loads(first.decode("utf-8"))
        self.assertEqual(data, build_snapshot(engine))
        self.assertEqual(list(data.keys()), sorted(data.keys()))
        self.assertEqual(first.decode("utf-8"), json.dumps(data, indent=2, sort_keys=True) + "\n")
        self.assertEqual(list(target.parent.glob("*.tmp")), [])

    def test_board_write_failure_leaves_old_snapshot_whole(self):
        engine = make_engine(self.root / "ledger.jsonl")
        create_task(engine)
        out = self.root / "out"
        target = out / "snapshot.json"
        write_snapshot(engine, str(target))
        old = target.read_bytes()
        target.chmod(0o444)
        try:
            with self.assertRaises(OSError):
                write_snapshot(engine, str(target))
            self.assertEqual(target.read_bytes(), old)
        finally:
            target.chmod(0o644)
        out.chmod(0o555)
        try:
            with self.assertRaises(OSError):
                write_snapshot(engine, str(target))
            self.assertEqual(target.read_bytes(), old)
        finally:
            out.chmod(0o755)
        self.assertEqual(list(out.glob("*.tmp")), [])

    def test_ledger_append_failure_leaves_old_state_whole(self):
        path = self.root / "ledger.jsonl"
        checkpoint = Path(str(path) + ".checkpoint.json")
        engine = make_engine(path)
        create_task(engine)
        old_ledger = path.read_bytes()
        old_checkpoint = checkpoint.read_bytes()

        path.chmod(0o444)
        try:
            with self.assertRaises(OSError):
                create_task(engine, objective="blocked-file")
            self.assertEqual(path.read_bytes(), old_ledger)
            self.assertEqual(checkpoint.read_bytes(), old_checkpoint)
        finally:
            path.chmod(0o644)

        checkpoint.chmod(0o444)
        try:
            with self.assertRaises(OSError):
                create_task(engine, objective="blocked-checkpoint")
            self.assertEqual(path.read_bytes(), old_ledger)
            self.assertEqual(checkpoint.read_bytes(), old_checkpoint)
        finally:
            checkpoint.chmod(0o644)

        self.root.chmod(0o555)
        try:
            with self.assertRaises(OSError):
                create_task(engine, objective="blocked-folder")
            self.assertEqual(path.read_bytes(), old_ledger)
            self.assertEqual(checkpoint.read_bytes(), old_checkpoint)
        finally:
            self.root.chmod(0o755)

        self.assertEqual(list(self.root.glob("*.tmp")), [])
        create_task(engine, objective="after-restore")
        self.assertEqual(len(Ledger(path)), 2)

    def test_ledger_append_rolls_back_if_checkpoint_replace_fails(self):
        path = self.root / "ledger.jsonl"
        checkpoint = Path(str(path) + ".checkpoint.json")
        engine = make_engine(path)
        create_task(engine)
        old_ledger = path.read_bytes()
        old_checkpoint = checkpoint.read_bytes()
        real_replace = os.replace
        calls = {"count": 0}

        def flaky_replace(src, dst):
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("simulated checkpoint replace failure")
            return real_replace(src, dst)

        with mock.patch("apollyon.storage.os.replace", side_effect=flaky_replace):
            with self.assertRaises(OSError):
                create_task(engine, objective="rollback")
        self.assertEqual(path.read_bytes(), old_ledger)
        self.assertEqual(checkpoint.read_bytes(), old_checkpoint)
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_reload_after_save_matches_state(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        task = create_task(engine)
        engine.advance_lifecycle(task.id, "orientation")
        engine.set_evidence_status(task.id, EvidenceStatus.REPORTED, ["ref://a"])
        rec = engine.submit_recommendation(task.id, summary="s", proposed_action="a")
        engine.record_review(rec.id, "approved", decided_by="Vacua", rationale="ok")
        reopened = make_engine(path)
        self.assertEqual(reopened.tasks[task.id].lifecycle, "orientation")
        self.assertEqual(reopened.tasks[task.id].evidence_status, "reported")
        self.assertEqual(reopened.tasks[task.id].evidence_refs, ["ref://a"])
        self.assertEqual(reopened.recommendations[rec.id].decision, "approved")
        self.assertEqual(len(reopened.reviews), 1)
        self.assertTrue(reopened.ledger.verify())
        self.assertEqual(build_snapshot(reopened), build_snapshot(engine))


class IdentifierPathTests(unittest.TestCase):
    BAD_IDS = [
        "",
        " ",
        "..",
        "../escape",
        "a/b",
        "a\\b",
        "a\x00b",
        "tásk",
        "任务",
        "a" * 129,
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bad_task_ids_refused_and_write_nothing(self):
        for index, bad in enumerate(self.BAD_IDS):
            with self.subTest(bad=bad):
                path = self.root / f"fresh-{index}" / "ledger.jsonl"
                engine = make_engine(path)
                with self.assertRaises(ValueError):
                    create_task(engine, task_id=bad)
                self.assertFalse(path.exists())
                self.assertFalse(path.parent.exists())

        path = self.root / "existing.jsonl"
        engine = make_engine(path)
        create_task(engine)
        before = path.read_bytes()
        for bad in self.BAD_IDS:
            with self.subTest(existing=bad):
                with self.assertRaises(ValueError):
                    create_task(engine, task_id=bad)
                self.assertEqual(path.read_bytes(), before)

    def test_bad_ids_in_cli_refused_plain_and_unchanged(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        task = create_task(engine)
        rec = engine.submit_recommendation(task.id, summary="s", proposed_action="a")
        before = path.read_bytes()
        for bad in self.BAD_IDS:
            with self.subTest(command="show", bad=bad):
                code, out, err = run_cli(
                    ["--ledger", str(path), "task", "show", bad]
                )
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                plain_error(self, err)
                self.assertEqual(path.read_bytes(), before)
        commands = [
            ["task", "show", "../escape"],
            ["task", "advance", "../escape", "--to", "orientation"],
            ["task", "status", "../escape", "--set", "reported"],
            ["recommend", "../escape", "--summary", "s", "--action", "a"],
            ["review", "../escape", "--decision", "approved", "--by", "Vacua"],
        ]
        for command in commands:
            with self.subTest(command=command):
                code, out, err = run_cli(["--ledger", str(path), *command])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                plain_error(self, err)
                self.assertEqual(path.read_bytes(), before)

    def test_symlink_ledger_checkpoint_snapshot_and_parent_never_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("SECRET-OUTSIDE", encoding="utf-8")
        outside_before = outside.read_bytes()

        store = self.root / "store"
        store.mkdir()
        link = store / "ledger.jsonl"
        link.symlink_to(outside)
        with self.assertRaises(ValueError) as caught:
            Ledger(link)
        self.assertIn("symlink", str(caught.exception).lower())
        self.assertEqual(outside.read_bytes(), outside_before)
        code, out, err = run_cli(["--ledger", str(link), "ledger"])
        self.assertEqual(code, 1)
        plain_error(self, err)
        self.assertEqual(outside.read_bytes(), outside_before)

        cp_store = self.root / "cp-store"
        cp_store.mkdir()
        cp_path = cp_store / "ledger.jsonl"
        engine = make_engine(cp_path)
        create_task(engine)
        checkpoint = Path(str(cp_path) + ".checkpoint.json")
        checkpoint.unlink()
        checkpoint.symlink_to(outside)
        with self.assertRaises(ValueError) as caught:
            Ledger(cp_path)
        self.assertIn("symlink", str(caught.exception).lower())
        self.assertEqual(outside.read_bytes(), outside_before)

        snap_store = self.root / "snap-store"
        snap_store.mkdir()
        snap_link = snap_store / "snapshot.json"
        snap_link.symlink_to(outside)
        with self.assertRaises(ValueError) as caught:
            write_snapshot(engine, str(snap_link))
        self.assertIn("symlink", str(caught.exception).lower())
        self.assertEqual(outside.read_bytes(), outside_before)

        outside_dir = self.root / "outside-dir"
        outside_dir.mkdir()
        parent_link = self.root / "linked-store"
        parent_link.symlink_to(outside_dir, target_is_directory=True)
        with self.assertRaises(ValueError) as caught:
            Ledger(parent_link / "ledger.jsonl")
        self.assertIn("symlink", str(caught.exception).lower())
        self.assertEqual(list(outside_dir.iterdir()), [])


class WorkflowBoardRulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_invalid_transition_refused_byte_identical(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        task = create_task(engine)
        before = path.read_bytes()
        with self.assertRaises(InvalidTransition):
            engine.advance_lifecycle(task.id, "closed")
        self.assertEqual(path.read_bytes(), before)
        code, out, err = run_cli(
            ["--ledger", str(path), "task", "advance", task.id, "--to", "closed"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        plain_error(self, err)
        self.assertEqual(path.read_bytes(), before)

    def test_missing_fields_and_wrong_types_refused_byte_identical(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        task = create_task(engine)
        rec = engine.submit_recommendation(task.id, summary="s", proposed_action="a")
        before = path.read_bytes()

        bad_calls = [
            lambda: create_task(engine, objective=""),
            lambda: create_task(engine, objective=123),
            lambda: create_task(engine, evidence_refs="not-a-list"),
            lambda: engine.submit_recommendation(task.id, summary="", proposed_action="a"),
            lambda: engine.submit_recommendation(task.id, summary=123, proposed_action="a"),
            lambda: engine.submit_recommendation(task.id, summary="s", proposed_action="a", evidence_refs="x"),
            lambda: engine.record_review(rec.id, "approved", decided_by=""),
            lambda: engine.record_review(rec.id, "approved", decided_by=123),
            lambda: engine.record_review(rec.id, 123, decided_by="Vacua"),
            lambda: engine.record_review(rec.id, "approved", decided_by="Vacua", rationale=123),
            lambda: engine.advance_lifecycle(task.id, 123),
            lambda: engine.set_evidence_status(task.id, 123),
            lambda: engine.set_evidence_status(task.id, EvidenceStatus.REPORTED, "x"),
            lambda: engine.ingest_inheritance(task.id, ["not", "a", "dict"]),
            lambda: engine.ingest_inheritance(task.id, {"status": []}),
            lambda: engine.record_review("../escape", "approved", decided_by="Vacua"),
        ]
        for call in bad_calls:
            with self.subTest(call=call):
                with self.assertRaises((ValueError, AuthorityError, InvalidTransition)):
                    call()
                self.assertEqual(path.read_bytes(), before)

    def test_duplicate_ids_and_repeated_review_refused_byte_identical(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        task = create_task(engine, task_id="task-0001")
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            create_task(engine, task_id="task-0001")
        self.assertEqual(path.read_bytes(), before)

        rec = engine.submit_recommendation(task.id, summary="s", proposed_action="a")
        engine.record_review(rec.id, "approved", decided_by="Vacua")
        before = path.read_bytes()
        with self.assertRaises(AuthorityError):
            engine.record_review(rec.id, "rejected", decided_by="Vacua")
        self.assertEqual(path.read_bytes(), before)
        code, out, err = run_cli(
            [
                "--ledger", str(path), "review", rec.id,
                "--decision", "rejected", "--by", "Vacua",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        plain_error(self, err)
        self.assertEqual(path.read_bytes(), before)

    def test_board_snapshot_does_not_change_state(self):
        path = self.root / "ledger.jsonl"
        engine = make_engine(path)
        create_task(engine)
        before = path.read_bytes()
        snapshot = build_snapshot(engine)
        self.assertEqual(path.read_bytes(), before)
        write_snapshot(engine, str(self.root / "snapshot.json"))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(snapshot["executes"], False)


class CliHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "ledger.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_bad_arguments_plain_single_line_and_exit_two(self):
        cases = [
            ["--ledger", str(self.path), "bogus"],
            ["--ledger", str(self.path), "task", "show", "task-0001", "--unknown"],
            ["--ledger", str(self.path), "task", "create", "--objective"],
            ["--ledger", str(self.path), "task"],
            ["--ledger", str(self.path), "--bogus"],
            ["--ledger", str(self.path), "--" + "x" * 10000],
        ]
        for argv in cases:
            with self.subTest(argv=argv[:4]):
                code, out, err = run_cli(argv)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                plain_error(self, err)
                self.assertLess(len(err), 1000)
        self.assertFalse(self.path.exists())

    def test_help_exits_zero_without_traceback(self):
        for argv in (["--help"], ["task", "--help"]):
            with self.subTest(argv=argv):
                code, out, err = run_cli(argv)
                self.assertEqual(code, 0)
                self.assertIn("usage:", out)
                self.assertEqual(err, "")
                self.assertNotIn("Traceback", out + err)

    def test_very_long_id_argument_plain_error_exit_one(self):
        code, out, err = run_cli(
            ["--ledger", str(self.path), "task", "show", "a" * 10000]
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        plain_error(self, err)
        self.assertFalse(self.path.exists())

    def test_no_secret_printed(self):
        secret = "SECRET-TOKEN-VALUE-123456789"
        old = os.environ.get("APOLLYON_TOKEN")
        os.environ["APOLLYON_TOKEN"] = secret
        try:
            engine = make_engine(self.path)
            task = create_task(engine)
            rec = engine.submit_recommendation(task.id, summary="s", proposed_action="a")
            commands = [
                ["--ledger", str(self.path), "task", "show", task.id],
                ["--ledger", str(self.path), "ledger"],
                ["--ledger", str(self.path), "task", "advance", task.id, "--to", "closed"],
                ["--ledger", str(self.path), "review", rec.id, "--decision", "approved", "--by", APOLLYON_ACTOR],
                ["--ledger", str(self.path), "bogus"],
            ]
            for argv in commands:
                code, out, err = run_cli(argv)
                self.assertNotIn(secret, out + err)
        finally:
            if old is None:
                os.environ.pop("APOLLYON_TOKEN", None)
            else:
                os.environ["APOLLYON_TOKEN"] = old

    def test_output_is_stable_and_json_keys_sorted(self):
        engine = make_engine(self.path)
        task = create_task(engine)
        rec = engine.submit_recommendation(task.id, summary="s", proposed_action="a")
        engine.record_review(rec.id, "approved", decided_by="Vacua")
        for argv in (
            ["--ledger", str(self.path), "task", "show", task.id],
            ["--ledger", str(self.path), "ledger"],
            ["--ledger", str(self.path), "ledger", "--verify"],
        ):
            first = run_cli(argv)
            second = run_cli(argv)
            self.assertEqual(first, second)
            self.assertEqual(first[0], 0)
            self.assertEqual(first[2], "")

        snapshot_one = json.dumps(build_snapshot(engine), sort_keys=True)
        snapshot_two = json.dumps(build_snapshot(engine), sort_keys=True)
        self.assertEqual(snapshot_one, snapshot_two)
        target = self.root / "snapshot.json"
        write_snapshot(engine, str(target))
        first_bytes = target.read_bytes()
        write_snapshot(engine, str(target))
        self.assertEqual(target.read_bytes(), first_bytes)
        data = json.loads(first_bytes.decode("utf-8"))
        self.assertEqual(list(data.keys()), sorted(data.keys()))

        code, out, err = run_cli(["--ledger", str(self.path), "--json", "ledger"])
        self.assertEqual(code, 2)
        plain_error(self, err)


if __name__ == "__main__":
    unittest.main()
