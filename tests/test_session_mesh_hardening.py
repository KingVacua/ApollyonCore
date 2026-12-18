"""Adversarial tests for the MCLL session mesh and local network lane."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from apollyon.network import LOCAL_DESTINATIONS, REQUIRED, admit
from session_mesh.engine import (
    MAX_STATE_BYTES,
    SessionMesh,
    Record,
)

ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "src" / "session_mesh" / "engine.py"
NETWORK_PATH = ROOT / "src" / "apollyon" / "network.py"


def make_record(record_id: str = "r1", **overrides) -> Record:
    params = dict(
        id=record_id,
        kind="decision",
        status="proposal",
        text=f"text-{record_id}",
        source="Vacua",
        session_id="session-1",
        created_at="2026-01-01T00:00:00Z",
        depends_on=[],
        supersedes=[],
        approval_id=None,
    )
    params.update(overrides)
    return Record(**params)


def plain_message(test: unittest.TestCase, message: str) -> None:
    test.assertTrue(message.strip())
    test.assertNotIn("\n", message)
    test.assertNotIn("Traceback", message)


def valid_network_record(**overrides) -> dict:
    record = {
        "status": "ACCEPTED_DESIGN",
        "purpose": "export snapshot",
        "source_identity": "local:engine",
        "destination_identity": "local:board",
        "direction": "outbound",
        "least_privilege_scope": "read snapshot",
        "expiry_or_review_date": "2026-11-19",
        "owner_approval_ref": "Vacua test",
    }
    record.update(overrides)
    return record


class StateFileInputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_file_starts_empty_without_writing(self):
        path = self.root / "missing" / "ledger.json"
        mesh = SessionMesh(path)
        self.assertEqual(mesh.records, [])
        self.assertEqual(mesh.nodes, set())
        self.assertFalse(path.exists())
        self.assertFalse(path.parent.exists())

    def test_bad_state_files_refused_without_rewriting(self):
        good_record = make_record().to_dict()
        cases = {
            "empty": b"",
            "whitespace": b"   \n",
            "corrupt": b"{not json",
            "truncated": b'{"nodes": [], "records": [',
            "top-list": b"[]",
            "top-null": b"null",
            "top-number": b"42",
            "empty-object": b"{}",
            "nodes-map": json.dumps({"nodes": {}, "records": []}).encode(),
            "records-map": json.dumps({"nodes": [], "records": {}}).encode(),
            "record-list": json.dumps({"nodes": [], "records": [["r1"]]}).encode(),
            "record-number": json.dumps({"nodes": [], "records": [12]}).encode(),
            "record-missing-field": json.dumps(
                {"nodes": [], "records": [{"id": "r1"}]}
            ).encode(),
            "record-extra-field": json.dumps(
                {"nodes": [], "records": [{**good_record, "extra": 1}]}
            ).encode(),
            "record-id-number": json.dumps(
                {"nodes": [], "records": [{**good_record, "id": 123}]}
            ).encode(),
            "record-id-null": json.dumps(
                {"nodes": [], "records": [{**good_record, "id": None}]}
            ).encode(),
            "record-kind-unknown": json.dumps(
                {"nodes": [], "records": [{**good_record, "kind": "mystery"}]}
            ).encode(),
            "record-status-unknown": json.dumps(
                {"nodes": [], "records": [{**good_record, "status": "done"}]}
            ).encode(),
            "record-source-empty": json.dumps(
                {"nodes": [], "records": [{**good_record, "source": ""}]}
            ).encode(),
            "record-session-empty": json.dumps(
                {"nodes": [], "records": [{**good_record, "session_id": ""}]}
            ).encode(),
            "record-depends-map": json.dumps(
                {"nodes": [], "records": [{**good_record, "depends_on": {"a": 1}}]}
            ).encode(),
            "record-depends-nested": json.dumps(
                {"nodes": [], "records": [{**good_record, "depends_on": [["x"]]}]}
            ).encode(),
            "record-canon-no-approval": json.dumps(
                {
                    "nodes": [],
                    "records": [
                        {**good_record, "status": "canon", "approval_id": None}
                    ],
                }
            ).encode(),
            "duplicate-record-id": json.dumps(
                {"nodes": [], "records": [good_record, good_record]}
            ).encode(),
            "node-bad-id": json.dumps(
                {"nodes": ["../escape"], "records": []}
            ).encode(),
            "node-number": json.dumps(
                {"nodes": [123], "records": []}
            ).encode(),
            "large": b"{" + b" " * (MAX_STATE_BYTES + 1),
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                path = self.root / f"{name}.json"
                path.write_bytes(content)
                before = path.read_bytes()
                with self.assertRaises(ValueError) as caught:
                    SessionMesh(path)
                message = str(caught.exception)
                self.assertIn(str(path), message)
                plain_message(self, message)
                self.assertEqual(path.read_bytes(), before)

    def test_existing_repo_data_still_loads(self):
        path = ROOT / "data" / "session-mesh" / "LS-VACUA-001.json"
        mesh = SessionMesh(path)
        self.assertEqual(len(mesh.records), 1)
        self.assertEqual(mesh.records[0].id, "APR-MCLL-001")
        self.assertEqual(mesh.nodes, {"session-2026-10-22-mcll-approval"})


class RecordInputTests(unittest.TestCase):
    BAD_IDS = [
        "",
        " ",
        "..",
        "../escape",
        "a/b",
        "a\\b",
        "a\x00b",
        "ták",
        "a" * 129,
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "ledger.json"
        self.mesh = SessionMesh(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bad_record_fields_refused_and_write_nothing(self):
        bad_records = []
        for bad in self.BAD_IDS:
            bad_records.append(make_record(id=bad))
            bad_records.append(make_record(session_id=bad))
        bad_records.extend(
            [
                make_record(source=""),
                make_record(source="   "),
                make_record(source=None),
                make_record(session_id=None),
                make_record(kind="mystery"),
                make_record(kind=None),
                make_record(status="done"),
                make_record(status=None),
                make_record(text=""),
                make_record(text=123),
                make_record(created_at=""),
                make_record(created_at=None),
                make_record(depends_on="not-a-list"),
                make_record(depends_on={"a": 1}),
                make_record(depends_on=[["nested"]]),
                make_record(depends_on=["../escape"]),
                make_record(supersedes="not-a-list"),
                make_record(supersedes=[123]),
                make_record(status="canon", approval_id=None),
                make_record(status="approved_rule", approval_id=""),
                make_record(approval_id="../escape"),
            ]
        )
        for record in bad_records:
            with self.subTest(record=record):
                with self.assertRaises(ValueError) as caught:
                    self.mesh.append(record)
                plain_message(self, str(caught.exception))
                self.assertFalse(self.path.exists())
                self.assertEqual(self.mesh.records, [])
                self.assertEqual(self.mesh.nodes, set())

        for bad in ({}, [], None, "record"):
            with self.subTest(non_record=bad):
                with self.assertRaises(ValueError) as caught:
                    self.mesh.append(bad)
                plain_message(self, str(caught.exception))
                self.assertFalse(self.path.exists())

    def test_missing_created_at_is_not_replaced_by_wall_clock(self):
        record = Record(
            id="r1",
            kind="decision",
            status="proposal",
            text="text",
            source="Vacua",
            session_id="session-1",
        )
        with self.assertRaises(ValueError) as caught:
            self.mesh.append(record)
        plain_message(self, str(caught.exception))
        self.assertFalse(self.path.exists())

    def test_join_and_handoff_bad_inputs_refused_and_write_nothing(self):
        for bad in self.BAD_IDS:
            with self.subTest(join=bad):
                with self.assertRaises(ValueError) as caught:
                    self.mesh.join(bad)
                plain_message(self, str(caught.exception))
                self.assertFalse(self.path.exists())
                self.assertEqual(self.mesh.nodes, set())

        bad_handoffs = [
            ("", "done", ["next"]),
            ("../escape", "done", ["next"]),
            ("session-1", "", ["next"]),
            ("session-1", 123, ["next"]),
            ("session-1", "done", "next"),
            ("session-1", "done", {"a": 1}),
            ("session-1", "done", {"next-a", "next-b"}),
            ("session-1", "done", [123]),
            ("session-1", "done", [""]),
            ("session-1", "done", None),
        ]
        for session_id, completed, actions in bad_handoffs:
            with self.subTest(session=session_id, completed=completed, actions=actions):
                with self.assertRaises(ValueError) as caught:
                    self.mesh.handoff(session_id, completed, actions)
                plain_message(self, str(caught.exception))
                self.assertFalse(self.path.exists())
                self.assertEqual(self.mesh.records, [])

    def test_valid_record_join_and_handoff_write_once(self):
        self.assertEqual(self.mesh.join("session-1"), "LS-VACUA-001")
        record = make_record()
        self.assertEqual(self.mesh.append(record).id, "r1")
        handoff = self.mesh.handoff(
            "session-1", "done", ["next"], created_at="2026-01-02T00:00:00Z"
        )
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in data["records"]], ["r1", handoff.id])
        self.assertEqual(data["nodes"], ["session-1"])


class OrderingAndDuplicateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "ledger.json"
        self.mesh = SessionMesh(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicate_record_id_refused_and_not_applied_twice(self):
        self.mesh.append(make_record("r1"))
        before = self.path.read_bytes()
        with self.assertRaises(ValueError) as caught:
            self.mesh.append(make_record("r1", text="different"))
        plain_message(self, str(caught.exception))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([r.id for r in self.mesh.records], ["r1"])

    def test_same_handoff_delivered_twice_is_duplicate(self):
        first = self.mesh.handoff("session-1", "done", ["next"])
        before = self.path.read_bytes()
        with self.assertRaises(ValueError) as caught:
            self.mesh.handoff("session-1", "done", ["next"])
        plain_message(self, str(caught.exception))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([r.id for r in self.mesh.records], [first.id])
        self.assertEqual(len(self.mesh.records), 1)

    def test_records_keep_insertion_order_on_reload(self):
        for record_id, created_at in (
            ("r-new", "2026-03-01T00:00:00Z"),
            ("r-old", "2026-01-01T00:00:00Z"),
        ):
            self.mesh.append(make_record(record_id, created_at=created_at))
        reopened = SessionMesh(self.path)
        self.assertEqual([r.id for r in reopened.records], ["r-new", "r-old"])
        allocated = reopened.allocate(2)
        self.assertEqual([r.id for r in allocated], ["r-new", "r-old"])


class IsolationAndLimitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_two_engines_do_not_share_mutable_state(self):
        path = self.root / "ledger.json"
        first = SessionMesh(path)
        first.append(make_record("r1", depends_on=["d1"]))
        second = SessionMesh(path)
        self.assertIsNot(first.records, second.records)
        self.assertIsNot(first.nodes, second.nodes)
        self.assertIsNot(first.records[0], second.records[0])
        self.assertIsNot(first.records[0].depends_on, second.records[0].depends_on)
        first.records[0].depends_on.append("d2")
        first.records.append(make_record("r2"))
        first.nodes.add("session-extra")
        self.assertEqual(second.records[0].depends_on, ["d1"])
        self.assertEqual([r.id for r in second.records], ["r1"])
        self.assertEqual(second.nodes, {"session-1"})

    def test_failed_load_keeps_previous_in_memory_state_and_file(self):
        path = self.root / "ledger.json"
        mesh = SessionMesh(path)
        mesh.append(make_record("r1"))
        old_records = [(r.id, r.text) for r in mesh.records]
        old_nodes = set(mesh.nodes)
        good = make_record("r2").to_dict()
        bad = {**good, "source": ""}
        path.write_text(
            json.dumps({"nodes": ["session-1"], "records": [good, bad]}),
            encoding="utf-8",
        )
        before = path.read_bytes()
        with self.assertRaises(ValueError) as caught:
            mesh.load()
        plain_message(self, str(caught.exception))
        self.assertEqual([(r.id, r.text) for r in mesh.records], old_records)
        self.assertEqual(mesh.nodes, old_nodes)
        self.assertEqual(path.read_bytes(), before)

    def test_read_only_file_and_folder_leave_old_state_whole(self):
        path = self.root / "ledger.json"
        mesh = SessionMesh(path)
        mesh.append(make_record("r1"))
        old_bytes = path.read_bytes()
        old_records = [r.id for r in mesh.records]
        old_nodes = set(mesh.nodes)

        path.chmod(0o444)
        try:
            with self.assertRaises(OSError) as caught:
                mesh.append(make_record("r2"))
            plain_message(self, str(caught.exception))
            self.assertEqual(path.read_bytes(), old_bytes)
            self.assertEqual([r.id for r in mesh.records], old_records)
            self.assertEqual(mesh.nodes, old_nodes)
        finally:
            path.chmod(0o644)

        self.root.chmod(0o555)
        try:
            with self.assertRaises(OSError) as caught:
                mesh.join("session-2")
            plain_message(self, str(caught.exception))
            self.assertEqual(path.read_bytes(), old_bytes)
            self.assertEqual([r.id for r in mesh.records], old_records)
            self.assertEqual(mesh.nodes, old_nodes)
        finally:
            self.root.chmod(0o755)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["ledger.json"])

    def test_oversized_save_refused_before_write(self):
        path = self.root / "ledger.json"
        mesh = SessionMesh(path)
        mesh.append(make_record("r1"))
        old_bytes = path.read_bytes()
        huge = make_record("r2", text="x" * (MAX_STATE_BYTES + 1))
        with self.assertRaises(ValueError) as caught:
            mesh.append(huge)
        plain_message(self, str(caught.exception))
        self.assertEqual(path.read_bytes(), old_bytes)
        self.assertEqual([r.id for r in mesh.records], ["r1"])

    def test_allocate_limit_validated_and_conflicts_never_evicted(self):
        path = self.root / "ledger.json"
        mesh = SessionMesh(path)
        mesh.append(make_record("c1", kind="conflict", status="conflict", text="one", depends_on=["d1"]))
        mesh.append(make_record("c2", kind="conflict", status="conflict", text="two", depends_on=["d1"]))
        mesh.append(make_record("p1", status="proposal", text="three"))
        for bad in (-1, "1", True, None):
            with self.subTest(limit=bad):
                with self.assertRaises(ValueError) as caught:
                    mesh.allocate(bad)
                plain_message(self, str(caught.exception))
        self.assertEqual([r.id for r in mesh.allocate(0)], ["c1", "c2"])
        self.assertEqual([r.id for r in mesh.allocate(1)], ["c1", "c2"])

        empty_path = self.root / "empty.json"
        empty = SessionMesh(empty_path)
        empty.append(make_record("p1", status="proposal"))
        empty.append(make_record("p2", status="proposal", text="another"))
        self.assertEqual(empty.allocate(0), [])
        self.assertEqual(len(empty.allocate(1)), 1)


class DeterminismTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, folder: Path) -> bytes:
        path = folder / "ledger.json"
        mesh = SessionMesh(path)
        mesh.join("session-b")
        mesh.join("session-a")
        mesh.append(
            make_record(
                "r1",
                kind="canon_fact",
                text="alpha",
                depends_on=["d1"],
                supersedes=["s1"],
            )
        )
        mesh.append(
            make_record(
                "r2",
                kind="conflict",
                status="conflict",
                text="beta",
                session_id="session-b",
                created_at="2026-01-02T00:00:00Z",
                depends_on=["d1"],
            )
        )
        mesh.handoff("session-a", "done", ["next", "more"])
        return path.read_bytes()

    def test_two_runs_same_inputs_byte_identical(self):
        first = self.build(self.root / "one")
        second = self.build(self.root / "two")
        self.assertEqual(first, second)
        self.assertEqual(
            json.dumps(
                [[a.id, b.id] for a, b in SessionMesh(self.root / "one" / "ledger.json").conflicts()],
                sort_keys=True,
            ),
            json.dumps(
                [[a.id, b.id] for a, b in SessionMesh(self.root / "two" / "ledger.json").conflicts()],
                sort_keys=True,
            ),
        )

    def test_output_independent_of_pythonhashseed(self):
        script = (
            "import json, tempfile\n"
            "from pathlib import Path\n"
            "from session_mesh.engine import SessionMesh, Record\n"
            "with tempfile.TemporaryDirectory() as tmp:\n"
            "    path = Path(tmp) / 'ledger.json'\n"
            "    mesh = SessionMesh(path)\n"
            "    mesh.join('session-b')\n"
            "    mesh.join('session-a')\n"
            "    mesh.append(Record(id='r1', kind='canon_fact', status='proposal', text='alpha', source='source-1', session_id='session-a', created_at='2026-01-01T00:00:00Z', depends_on=['d1'], supersedes=['s1']))\n"
            "    mesh.append(Record(id='r2', kind='conflict', status='conflict', text='beta', source='source-2', session_id='session-b', created_at='2026-01-02T00:00:00Z', depends_on=['d1']))\n"
            "    mesh.handoff('session-a', 'done', ['next', 'more'])\n"
            "    print(json.dumps({'file': path.read_text(encoding='utf-8'), 'conflicts': [[a.id, b.id] for a, b in mesh.conflicts()], 'allocated': [r.id for r in mesh.allocate(2)]}, sort_keys=True))\n"
        )
        outputs = []
        for seed in ("0", "1"):
            env = dict(os.environ)
            env["PYTHONHASHSEED"] = seed
            env["PYTHONPATH"] = str(ROOT / "src")
            completed = subprocess.run(
                [sys.executable, "-c", script],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertNotIn("Traceback", completed.stderr)
            outputs.append(completed.stdout)
        self.assertEqual(outputs[0], outputs[1])


class NetworkLaneHardeningTests(unittest.TestCase):
    def test_bad_shapes_are_denied_without_traceback(self):
        for bad in (None, [], ["local:board"], "record", 0, 123, {}):
            with self.subTest(record=bad):
                result = admit(bad)
                self.assertEqual(result["decision"], "DENY")
                self.assertIs(result["socket_opened"], False)
                self.assertIs(result["executes"], False)
                self.assertEqual(result["missing"], list(REQUIRED))
                plain_message(self, json.dumps(result, sort_keys=True))

        for key in REQUIRED:
            for bad_value in (None, 123, ["nested"], {"a": 1}, "", "   "):
                with self.subTest(key=key, value=bad_value):
                    result = admit(valid_network_record(**{key: bad_value}))
                    self.assertEqual(result["decision"], "DENY")
                    self.assertIn(key, result["missing"])
                    self.assertIs(result["socket_opened"], False)

        for bad_status in (None, 123, ["ACCEPTED_DESIGN"], "accepted_design"):
            with self.subTest(status=bad_status):
                result = admit(valid_network_record(status=bad_status))
                self.assertEqual(result["decision"], "DENY")
                self.assertEqual(result["reason"], "incomplete admission")

        result = admit(valid_network_record(destination_identity=["local:board"]))
        self.assertEqual(result["decision"], "DENY")
        self.assertIn("destination_identity", result["missing"])
        self.assertEqual(result["reason"], "incomplete admission")
        result = admit(valid_network_record(direction={"outbound": True}))
        self.assertEqual(result["decision"], "DENY")
        self.assertIn("direction", result["missing"])
        result = admit(
            valid_network_record(destination_identity="https://example.invalid")
        )
        self.assertEqual(result["decision"], "DENY")
        self.assertEqual(result["reason"], "unfamiliar destination")
        result = admit(valid_network_record(direction="sideways"))
        self.assertEqual(result["decision"], "DENY")
        self.assertEqual(result["reason"], "unknown direction")

    def test_valid_local_destinations_allow_without_network_or_secrets(self):
        secret = "SECRET-TOKEN-VALUE-123456789"
        old = os.environ.get("APOLLYON_TOKEN")
        os.environ["APOLLYON_TOKEN"] = secret
        try:
            before_threads = threading.active_count()
            with mock.patch("socket.socket", side_effect=AssertionError("network call")):
                with mock.patch("socket.create_connection", side_effect=AssertionError("network call")):
                    with mock.patch("socket.getaddrinfo", side_effect=AssertionError("network call")):
                        for destination in sorted(LOCAL_DESTINATIONS):
                            result = admit(
                                valid_network_record(destination_identity=destination)
                            )
                            self.assertEqual(result["decision"], "ALLOW_LOCAL_ONLY")
                            self.assertIs(result["socket_opened"], False)
                            self.assertIs(result["executes"], False)
                            self.assertNotIn(secret, json.dumps(result, sort_keys=True))
            self.assertEqual(threading.active_count(), before_threads)
        finally:
            if old is None:
                os.environ.pop("APOLLYON_TOKEN", None)
            else:
                os.environ["APOLLYON_TOKEN"] = old

    def test_network_decision_is_deterministic(self):
        record = valid_network_record()
        first = json.dumps(admit(record), sort_keys=True)
        second = json.dumps(admit(dict(record)), sort_keys=True)
        self.assertEqual(first, second)
        bad = valid_network_record(purpose=None)
        self.assertEqual(
            json.dumps(admit(bad), sort_keys=True),
            json.dumps(admit(dict(bad)), sort_keys=True),
        )

    def test_engine_and_network_sources_do_not_import_network_or_read_env(self):
        for path in (ENGINE_PATH, NETWORK_PATH):
            source = path.read_text(encoding="utf-8")
            for forbidden in (
                "import socket",
                "from socket",
                "urllib",
                "requests",
                "http.client",
                "os.environ",
                "getenv",
            ):
                with self.subTest(path=path.name, forbidden=forbidden):
                    self.assertNotIn(forbidden, source)

    def test_engine_operations_do_not_start_threads_or_open_sockets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            before_threads = threading.active_count()
            with mock.patch("socket.socket", side_effect=AssertionError("network call")):
                with mock.patch("socket.create_connection", side_effect=AssertionError("network call")):
                    mesh = SessionMesh(path)
                    mesh.join("session-1")
                    record = make_record("r1")
                    mesh.append(record)
                    mesh.handoff("session-1", "done", ["next"])
                    SessionMesh(path).load()
            self.assertEqual(threading.active_count(), before_threads)


if __name__ == "__main__":
    unittest.main()
