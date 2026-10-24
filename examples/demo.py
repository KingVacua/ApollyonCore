"""End-to-end demo — fully synthetic. No model key, no network, no services.

Everything below is fictional fixture data: the task, the evidence
references, and the operator label 'DemoOperator'. Nothing in this demo
establishes a real approval, policy, capability readiness, or any
approval by any real person.

Run:  python examples/demo.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from apollyon.models import AuthorityError, InvalidTransition
from apollyon.workflow import APOLLYON_ACTOR, WorkflowEngine


def main() -> None:
    print("DEMO — synthetic data only. Establishes no real approval, "
          "policy, or capability readiness.\n")

    with tempfile.TemporaryDirectory() as tmp:
        ledger = Path(tmp) / "ledger.jsonl"

        print("== create task (fictional fixture) ==")
        engine = WorkflowEngine(str(ledger))
        task = engine.create_task(
            objective="[demo-fixture] Prepare fictional demo register v0.2",
            scope="[demo-fixture] demo docs only; no runtime changes",
            owner="DemoOperator",
            stop_condition="[demo-fixture] demo ends",
            evidence_refs=["fixture://demo/evidence-001"],
        )
        print(f"created {task.id} lifecycle={task.lifecycle} "
              f"status={task.evidence_status}")

        print("\n== advance lifecycle: intake -> orientation ==")
        task = engine.advance_lifecycle(task.id, "orientation")
        print(f"lifecycle={task.lifecycle}")

        print("\n== rejected invalid transition: orientation -> closed ==")
        try:
            engine.advance_lifecycle(task.id, "closed")
        except InvalidTransition as exc:
            print(f"blocked as designed: {exc}")

        print("\n== submit recommendation (apollyon voice) ==")
        rec = engine.submit_recommendation(
            task.id,
            summary="[demo-fixture] Mark fictional demo item as reviewed",
            proposed_action="[demo-fixture] edit the demo register section",
            evidence_refs=["fixture://demo/evidence-002"],
        )
        print(f"submitted {rec.id} decision={rec.decision}")

        print("\n== review recording rejects the reserved apollyon label ==")
        try:
            engine.record_review(rec.id, "approved",
                                 decided_by=APOLLYON_ACTOR)
        except AuthorityError as exc:
            print(f"blocked as designed: {exc}")

        print("\n== operator records the decision (label, not "
              "authentication) ==")
        outcome = engine.record_review(
            rec.id, "approved", decided_by="DemoOperator",
            rationale="[demo-fixture] fixture evidence only",
        )
        print(f"{outcome.decision} by {outcome.decided_by} "
              f"(recorded; nothing executed)")

        print("\n== persistence: reopen from ledger ==")
        engine2 = WorkflowEngine(str(ledger))
        task2 = engine2.tasks[task.id]
        rec2 = engine2.recommendations[rec.id]
        print(f"replayed: lifecycle={task2.lifecycle} "
              f"status={task2.evidence_status} decision={rec2.decision}")

        print("\n== evidence status is independent of lifecycle ==")
        task2 = engine2.set_evidence_status(
            task.id, "verified",
            evidence_refs=["fixture://demo/evidence-003"],
        )
        print(f"evidence_status={task2.evidence_status} "
              f"(lifecycle still {task2.lifecycle})")

        engine2.ledger.verify()
        print("\nledger chain verified. demo complete.")

        print("\nReminder: this demo recorded a fictional operator's "
              "label on fixture evidence. It demonstrates engine "
              "mechanics only — no real approval, policy, or capability "
              "readiness.")


if __name__ == "__main__":
    main()
