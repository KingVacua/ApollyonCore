"""Adversarial tests for the inheritance, proposed, and model rule modules."""
from __future__ import annotations

import ast
import copy
import json
import os
import subprocess
import sys
import unittest
from dataclasses import asdict
from pathlib import Path

from apollyon import proposed
from apollyon.inheritance import judge
from apollyon.models import (
    Recommendation,
    ReviewOutcome,
    Task,
    require_boundary,
    validate_identifier,
)
from apollyon.proposed import KERNELS, component_record


class RuleTestCase(unittest.TestCase):
    def assert_field_error(self, field: str, call) -> None:
        with self.assertRaises(ValueError) as caught:
            call()
        message = str(caught.exception)
        self.assertNotIn("\n", message)
        self.assertIn(field, message)
        self.assertNotIn("Traceback", message)

    def assert_domain_quarantine(self, record, *needles: str) -> dict:
        before = copy.deepcopy(record)
        result = judge(record)
        self.assertEqual(record, before)
        self.assertEqual(result["disposition"], "QUARANTINE")
        self.assertFalse(result["executes"])
        self.assertFalse(result["socket_opened"])
        for needle in needles:
            self.assertIn(needle, result["reasons"])
        return result


class InheritanceHardeningTests(RuleTestCase):
    def test_worthy_record_is_accepted_and_not_mutated(self):
        record = {
            "source_ref": "memory",
            "claim": "conflict stays sticky",
            "trust_class": "owner_approved",
            "status": "proposed",
            "effects": ["log"],
            "evidence_refs": ["ref://a"],
        }
        before = copy.deepcopy(record)
        first = judge(record)
        self.assertEqual(record, before)
        self.assertEqual(first["disposition"], "ACCEPT")
        self.assertEqual(first["reasons"], [])
        self.assertFalse(first["executes"])
        self.assertFalse(first["socket_opened"])
        self.assertEqual(
            list(first), ["disposition", "reasons", "executes", "socket_opened"]
        )
        self.assertEqual(judge(copy.deepcopy(record)), first)

    def test_missing_and_null_fields_quarantine_with_reasons(self):
        self.assert_domain_quarantine(
            {}, "missing source", "missing claim", "trust class is not worthy"
        )
        self.assert_domain_quarantine(
            None, "missing source", "missing claim", "trust class is not worthy"
        )
        self.assert_domain_quarantine(
            {"source_ref": None, "claim": None, "trust_class": None},
            "missing source",
            "missing claim",
            "trust class is not worthy",
        )
        self.assert_domain_quarantine(
            {"source_ref": "", "claim": "   ", "trust_class": ""},
            "missing source",
            "missing claim",
            "trust class is not worthy",
        )

    def test_optional_fields_keep_working(self):
        result = judge(
            {
                "source_ref": "memory",
                "claim": "c",
                "trust_class": "source_backed",
                "status": None,
                "effects": None,
            }
        )
        self.assertEqual(result["disposition"], "ACCEPT")
        result = judge(
            {"source_ref": "memory", "claim": "c", "trust_class": "owner_approved"}
        )
        self.assertEqual(result["disposition"], "ACCEPT")

    def test_unknown_fields_and_unknown_inheritance_concepts_refused(self):
        valid = {
            "source_ref": "memory",
            "claim": "c",
            "trust_class": "owner_approved",
        }
        for extra in ("extra", "id", "parent", "parents", "inherits_from", "ancestors"):
            with self.subTest(extra=extra):
                record = dict(valid, **{extra: "x"})
                before = copy.deepcopy(record)
                self.assert_field_error(extra, lambda record=record: judge(record))
                self.assertEqual(record, before)
        with self.assertRaises(ValueError) as caught:
            judge({**valid, 1: "x"})
        self.assertIn("1", str(caught.exception))

    def test_wrong_types_are_refused_without_coercion(self):
        base = {
            "source_ref": "memory",
            "claim": "c",
            "trust_class": "owner_approved",
        }
        cases = [
            ("record", lambda: judge(["not", "a", "map"])),
            ("record", lambda: judge("text")),
            ("record", lambda: judge(123)),
            ("source_ref", lambda: judge(dict(base, source_ref=123))),
            ("source_ref", lambda: judge(dict(base, source_ref=["x"]))),
            ("source_ref", lambda: judge(dict(base, source_ref={"x": 1}))),
            ("claim", lambda: judge(dict(base, claim=123))),
            ("claim", lambda: judge(dict(base, claim=["x"]))),
            ("claim", lambda: judge(dict(base, claim={"x": 1}))),
            ("trust_class", lambda: judge(dict(base, trust_class=123))),
            ("trust_class", lambda: judge(dict(base, trust_class=["owner_approved"]))),
            ("trust_class", lambda: judge(dict(base, trust_class={"x": 1}))),
            ("effects", lambda: judge(dict(base, effects="open_socket"))),
            ("effects", lambda: judge(dict(base, effects={"open_socket": True}))),
            ("effects", lambda: judge(dict(base, effects=123))),
            ("effects", lambda: judge(dict(base, effects=[123]))),
            ("effects", lambda: judge(dict(base, effects=["ok", ["nested"]]))),
            ("effects", lambda: judge(dict(base, effects=["ok", {"x": 1}]))),
            ("effects", lambda: judge(dict(base, effects=["ok", ""]))),
            ("status", lambda: judge(dict(base, status=[]))),
            ("status", lambda: judge(dict(base, status=123))),
            ("status", lambda: judge(dict(base, status={"x": 1}))),
            ("evidence_refs", lambda: judge(dict(base, evidence_refs="ref://a"))),
            ("evidence_refs", lambda: judge(dict(base, evidence_refs={"a": 1}))),
            ("evidence_refs", lambda: judge(dict(base, evidence_refs=[123]))),
            ("evidence_refs", lambda: judge(dict(base, evidence_refs=[""]))),
        ]
        for field, call in cases:
            with self.subTest(field=field):
                self.assert_field_error(field, call)

    def test_very_long_unicode_and_control_values_refused(self):
        base = {
            "source_ref": "memory",
            "claim": "c",
            "trust_class": "owner_approved",
        }
        long = "a" * 5000
        cases = [
            ("source_ref", dict(base, source_ref=long)),
            ("claim", dict(base, claim=long)),
            ("trust_class", dict(base, trust_class=long)),
            ("effects", dict(base, effects=[long])),
            ("status", dict(base, status=long)),
            ("evidence_refs", dict(base, evidence_refs=[long])),
            ("source_ref", dict(base, source_ref="tásk")),
            ("claim", dict(base, claim="任务")),
            ("trust_class", dict(base, trust_class="owner\napproved")),
            ("status", dict(base, status="proposed\x00")),
            ("effects", dict(base, effects=["open_socket\n"])),
            ("evidence_refs", dict(base, evidence_refs=["ref://a\x00"])),
        ]
        for field, record in cases:
            with self.subTest(field=field, value=repr(record.get(field))[:50]):
                before = copy.deepcopy(record)
                self.assert_field_error(field, lambda record=record: judge(record))
                self.assertEqual(record, before)

    def test_rogue_effects_and_status_quarantine_deterministically(self):
        result = self.assert_domain_quarantine(
            {
                "source_ref": "memory",
                "claim": "open a port and deploy",
                "trust_class": "owner_approved",
                "effects": ["deploy", "open_socket", "execute"],
                "status": "approved",
            },
            "rogue effect: deploy, execute, open_socket",
            "rogue status",
        )
        self.assertEqual(
            result["reasons"][-2:],
            ["rogue effect: deploy, execute, open_socket", "rogue status"],
        )


class ProposedHardeningTests(RuleTestCase):
    def test_component_record_is_fresh_deterministic_and_unbound(self):
        first = component_record()
        before = copy.deepcopy(first)
        self.assertEqual(first, before)
        self.assertEqual(first["status_vocabulary"], proposed.PROPOSED)
        self.assertEqual(first["executes"], False)
        self.assertEqual(
            [item["name"] for item in first["kernels"]], list(KERNELS)
        )
        self.assertEqual(
            list(first), ["status_vocabulary", "kernels", "components", "executes"]
        )
        self.assertEqual(
            list(first["components"]),
            [
                "seel", "ap_con", "recordkeeper", "qcore",
                "energy_manager", "operations_board",
            ],
        )

        first["components"]["seel"]["status"] = "HACKED"
        first["kernels"].append({"name": "extra"})
        second = component_record()
        self.assertEqual(second, before)
        self.assertIsNot(first, second)
        self.assertIsNot(first["components"], second["components"])
        self.assertIsNot(first["components"]["seel"], second["components"]["seel"])
        self.assertIsNot(first["kernels"][0], second["kernels"][0])
        self.assertEqual(second["components"]["seel"]["status"], proposed.PROPOSED)
        self.assert_field_error("extra", lambda: component_record(extra="x"))
        self.assert_field_error("arguments", lambda: component_record("x"))

    def test_public_component_map_mutation_does_not_change_builder(self):
        before = copy.deepcopy(proposed.COMPONENTS)
        try:
            proposed.COMPONENTS["seel"]["status"] = "HACKED"
            built = component_record()
            self.assertEqual(built["components"]["seel"]["status"], proposed.PROPOSED)
        finally:
            proposed.COMPONENTS.clear()
            proposed.COMPONENTS.update(before)


class ModelsHardeningTests(RuleTestCase):
    def task_kwargs(self, **overrides):
        params = dict(
            id="task-1",
            objective="o",
            scope="s",
            owner="Vacua",
            stop_condition="done",
        )
        params.update(overrides)
        return params

    def rec_kwargs(self, **overrides):
        params = dict(
            id="rec-1",
            task_id="task-1",
            summary="s",
            proposed_action="a",
            evidence_refs=["ref://a"],
        )
        params.update(overrides)
        return params

    def review_kwargs(self, **overrides):
        params = dict(
            recommendation_id="rec-1",
            decision="approved",
            decided_by="Vacua",
            rationale="",
        )
        params.update(overrides)
        return params

    def test_identifier_and_boundary_validation(self):
        bad_ids = [
            "", " ", ".", "..", "../escape", "a/b", "a\\b", "a\x00b",
            "tásk", "任务", "a\nb", "a\n", "a\r", "a" * 129, None, 123,
            ["a"], {"a": 1}, True,
        ]
        for bad in bad_ids:
            with self.subTest(bad=repr(bad)[:40]):
                self.assert_field_error("id", lambda bad=bad: validate_identifier("id", bad))

        bad_boundaries = [
            "", "   ", None, 123, ["x"], {"x": 1}, True,
            "x" * 5000, "tásk", "任务", "line\nbreak", "tab\there", "null\x00byte",
        ]
        for bad in bad_boundaries:
            with self.subTest(bad=repr(bad)[:40]):
                self.assert_field_error(
                    "objective", lambda bad=bad: require_boundary("objective", bad)
                )
        self.assertEqual(require_boundary("objective", "  o  "), "o")

    def test_task_validates_fields_copies_refs_and_is_deterministic(self):
        refs = ["ref://a", "ref://b"]
        refs_before = copy.deepcopy(refs)
        first = Task(**self.task_kwargs(evidence_refs=refs))
        self.assertEqual(refs, refs_before)
        self.assertEqual(first.created_at, "")
        self.assertEqual(first.updated_at, "")
        self.assertEqual(first.evidence_refs, refs_before)
        refs.append("ref://mutated")
        self.assertEqual(first.evidence_refs, refs_before)
        self.assertIsNot(first.evidence_refs, refs)
        second = Task(**self.task_kwargs(evidence_refs=refs_before))
        self.assertEqual(first, second)
        self.assertEqual(repr(first), repr(second))
        self.assertIsNot(second.evidence_refs, first.evidence_refs)

        with_ts = Task(
            **self.task_kwargs(
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            )
        )
        self.assertEqual(with_ts.created_at, "2026-01-01T00:00:00+00:00")
        with_ts.touch("2026-01-02T00:00:00+00:00")
        self.assertEqual(with_ts.updated_at, "2026-01-02T00:00:00+00:00")
        with_ts.touch()
        self.assertEqual(with_ts.updated_at, "2026-01-02T00:00:00+00:00")

        bad_fields = [
            ("id", dict(self.task_kwargs(), id="../escape")),
            ("objective", self.task_kwargs(objective=None)),
            ("objective", self.task_kwargs(objective=123)),
            ("objective", self.task_kwargs(objective=["o"])),
            ("objective", self.task_kwargs(objective="x" * 5000)),
            ("objective", self.task_kwargs(objective="tásk")),
            ("objective", self.task_kwargs(objective="bad\nline")),
            ("scope", self.task_kwargs(scope="")),
            ("owner", self.task_kwargs(owner=123)),
            ("stop_condition", self.task_kwargs(stop_condition=["done"])),
            ("lifecycle", self.task_kwargs(lifecycle="flying")),
            ("lifecycle", self.task_kwargs(lifecycle=123)),
            ("evidence_status", self.task_kwargs(evidence_status="done")),
            ("evidence_status", self.task_kwargs(evidence_status=[])),
            ("evidence_refs", self.task_kwargs(evidence_refs="ref://a")),
            ("evidence_refs", self.task_kwargs(evidence_refs=None)),
            ("evidence_refs", self.task_kwargs(evidence_refs=[123])),
            ("evidence_refs", self.task_kwargs(evidence_refs=[""])),
            ("evidence_refs", self.task_kwargs(evidence_refs=["tásk"])),
            ("evidence_refs", self.task_kwargs(evidence_refs=["ref\x00a"])),
            ("evidence_refs", self.task_kwargs(evidence_refs=["x" * 5000])),
            ("created_at", self.task_kwargs(created_at=None)),
            ("created_at", self.task_kwargs(created_at=123)),
            ("created_at", self.task_kwargs(created_at="bad\nline")),
            ("updated_at", self.task_kwargs(updated_at=["x"])),
        ]
        for field, kwargs in bad_fields:
            with self.subTest(field=field, value=repr(kwargs.get(field))[:50]):
                self.assert_field_error(field, lambda kwargs=kwargs: Task(**kwargs))

        self.assert_field_error(
            "extra", lambda: Task(**self.task_kwargs(), extra="x")
        )
        self.assert_field_error(
            "scope", lambda: Task(id="task-1", objective="o")
        )
        with self.assertRaises(ValueError) as caught:
            with_ts.touch(123)
        self.assertIn("updated_at", str(caught.exception))

    def test_recommendation_validates_fields_and_copies_refs(self):
        refs = ["ref://a"]
        refs_before = copy.deepcopy(refs)
        rec = Recommendation(**self.rec_kwargs(evidence_refs=refs))
        self.assertEqual(refs, refs_before)
        self.assertEqual(rec.submitted_by, "apollyon")
        self.assertEqual(rec.submitted_at, "")
        self.assertEqual(rec.decision, "pending")
        self.assertFalse(rec.is_decided)
        refs.append("ref://mutated")
        self.assertEqual(rec.evidence_refs, refs_before)
        self.assertIsNot(rec.evidence_refs, refs)

        bad_fields = [
            ("id", self.rec_kwargs(id="../escape")),
            ("task_id", self.rec_kwargs(task_id="bad/id")),
            ("summary", self.rec_kwargs(summary="")),
            ("summary", self.rec_kwargs(summary=None)),
            ("summary", self.rec_kwargs(summary=123)),
            ("summary", self.rec_kwargs(summary=["s"])),
            ("summary", self.rec_kwargs(summary="tásk")),
            ("summary", self.rec_kwargs(summary="bad\nline")),
            ("summary", self.rec_kwargs(summary="x" * 5000)),
            ("proposed_action", self.rec_kwargs(proposed_action="")),
            ("proposed_action", self.rec_kwargs(proposed_action=123)),
            ("proposed_action", self.rec_kwargs(proposed_action=["a"])),
            ("evidence_refs", self.rec_kwargs(evidence_refs="ref://a")),
            ("evidence_refs", self.rec_kwargs(evidence_refs=None)),
            ("evidence_refs", self.rec_kwargs(evidence_refs=[None])),
            ("submitted_by", self.rec_kwargs(submitted_by="")),
            ("submitted_by", self.rec_kwargs(submitted_by=123)),
            ("submitted_by", self.rec_kwargs(submitted_by="apollyon\n")),
            ("submitted_at", self.rec_kwargs(submitted_at=None)),
            ("submitted_at", self.rec_kwargs(submitted_at=123)),
            ("decision", self.rec_kwargs(decision="maybe")),
            ("decision", self.rec_kwargs(decision=123)),
            ("decision", self.rec_kwargs(decision=[])),
        ]
        for field, kwargs in bad_fields:
            with self.subTest(field=field, value=repr(kwargs.get(field))[:50]):
                self.assert_field_error(
                    field, lambda kwargs=kwargs: Recommendation(**kwargs)
                )
        self.assert_field_error(
            "extra", lambda: Recommendation(**self.rec_kwargs(), extra="x")
        )
        self.assert_field_error(
            "evidence_refs",
            lambda: Recommendation(
                id="rec-1", task_id="task-1", summary="s", proposed_action="a"
            ),
        )

    def test_review_outcome_validates_fields_and_copies_refs(self):
        refs = ["ref://a"]
        refs_before = copy.deepcopy(refs)
        outcome = ReviewOutcome(**self.review_kwargs(evidence_refs=refs))
        self.assertEqual(refs, refs_before)
        self.assertEqual(outcome.evidence_refs, refs_before)
        self.assertEqual(outcome.decided_at, "")
        refs.append("ref://mutated")
        self.assertEqual(outcome.evidence_refs, refs_before)
        self.assertIsNot(outcome.evidence_refs, refs)

        bad_fields = [
            ("recommendation_id", self.review_kwargs(recommendation_id="bad/id")),
            ("decision", self.review_kwargs(decision="maybe")),
            ("decision", self.review_kwargs(decision=123)),
            ("decision", self.review_kwargs(decision=["approved"])),
            ("decided_by", self.review_kwargs(decided_by="")),
            ("decided_by", self.review_kwargs(decided_by=123)),
            ("decided_by", self.review_kwargs(decided_by=["Vacua"])),
            ("decided_by", self.review_kwargs(decided_by="tásk")),
            ("decided_by", self.review_kwargs(decided_by="bad\nline")),
            ("rationale", self.review_kwargs(rationale=123)),
            ("rationale", self.review_kwargs(rationale=["x"])),
            ("rationale", self.review_kwargs(rationale="tásk")),
            ("rationale", self.review_kwargs(rationale="bad\x00line")),
            ("rationale", self.review_kwargs(rationale="x" * 5000)),
            ("evidence_refs", self.review_kwargs(evidence_refs="ref://a")),
            ("evidence_refs", self.review_kwargs(evidence_refs=None)),
            ("evidence_refs", self.review_kwargs(evidence_refs=[1])),
            ("decided_at", self.review_kwargs(decided_at=None)),
            ("decided_at", self.review_kwargs(decided_at=123)),
        ]
        for field, kwargs in bad_fields:
            with self.subTest(field=field, value=repr(kwargs.get(field))[:50]):
                self.assert_field_error(
                    field, lambda kwargs=kwargs: ReviewOutcome(**kwargs)
                )
        self.assert_field_error(
            "extra", lambda: ReviewOutcome(**self.review_kwargs(), extra="x")
        )
        self.assert_field_error(
            "rationale",
            lambda: ReviewOutcome(
                recommendation_id="rec-1", decision="approved", decided_by="Vacua"
            ),
        )

    def test_rule_modules_have_no_wall_clock_file_network_or_random_imports(self):
        root = Path(__file__).resolve().parent.parent / "src" / "apollyon"
        forbidden_modules = {
            "datetime", "time", "random", "socket", "urllib", "http",
            "requests", "subprocess", "pathlib", "os",
        }
        for name in ("models.py", "inheritance.py", "proposed.py"):
            source = (root / name).read_text(encoding="utf-8")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        with self.subTest(module=name, imported=alias.name):
                            self.assertNotIn(alias.name.split(".")[0], forbidden_modules)
                elif isinstance(node, ast.ImportFrom):
                    with self.subTest(module=name, imported=node.module):
                        self.assertNotIn(
                            (node.module or "").split(".")[0], forbidden_modules
                        )
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        with self.subTest(module=name, call=node.func.id):
                            self.assertNotEqual(node.func.id, "open")
                    elif isinstance(node.func, ast.Attribute):
                        with self.subTest(module=name, call=node.func.attr):
                            self.assertNotIn(
                                node.func.attr,
                                {"getenv", "system", "popen", "urlopen"},
                            )

    def test_hash_seed_determinism(self):
        root = Path(__file__).resolve().parent.parent
        script = f"""
import json
from dataclasses import asdict
from apollyon.inheritance import judge
from apollyon.models import Recommendation, ReviewOutcome, Task
from apollyon.proposed import component_record

out = {{
    "judge": judge({{
        "source_ref": "memory",
        "claim": "c",
        "trust_class": "owner_approved",
        "effects": ["open_socket", "execute", "deploy"],
        "status": "proposed",
    }}),
    "proposed": component_record(),
    "task": asdict(Task(
        id="task-1", objective="o", scope="s", owner="Vacua",
        stop_condition="done", evidence_refs=["ref://a"],
    )),
    "recommendation": asdict(Recommendation(
        id="rec-1", task_id="task-1", summary="s",
        proposed_action="a", evidence_refs=["ref://a"],
    )),
    "review": asdict(ReviewOutcome(
        recommendation_id="rec-1", decision="approved",
        decided_by="Vacua", rationale="",
    )),
}}
print(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
"""
        outputs = []
        for seed in ("0", "1"):
            env = dict(os.environ)
            env["PYTHONHASHSEED"] = seed
            env["PYTHONPATH"] = str(root / "src")
            env["APOLLYON_TOKEN"] = "SECRET-RULE-TOKEN"
            data = subprocess.check_output(
                [sys.executable, "-c", script], env=env, cwd=str(root)
            )
            self.assertNotIn(b"SECRET-RULE-TOKEN", data)
            outputs.append(data)
        self.assertEqual(outputs[0], outputs[1])
        json.loads(outputs[0].decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
