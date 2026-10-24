"""End-to-end demo: no model key, no network, no external services.

Run:  python examples/demo.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from apollyon.models import AuthorityError, InvalidTransition
from apollyon.workflow import APOLLYON_ACTOR, WorkflowEngine


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ledger = Path(tmp) / "ledger.jsonl"

        print("== create task ==")
        engine = WorkflowEngine(str(ledger))
        task = engine.create_task(
            objective="Publish the capability register v0.2",
            scope="docs only; no runtime changes",
            owner="Vacua",
            stop_condition="Register reviewed by Vacua or 2 review cycles pass",
            evidence_refs=["docs/capability-register-v0.1"],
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
            summary="Promote QCore anomaly-detection lane to 'close' in "
                    "the register",
            proposed_action="Edit docs/capability-register-v0.1, section "
                            "QCore: readiness close -> ready",
            evidence_refs=["docs/session-mesh/MCLL-v0.1.md"],
        )
        print(f"submitted {rec.id} decision={rec.decision}")

        print("\n== engine cannot approve its own recommendation ==")
        try:
            engine.record_review(rec.id, "approved", decided_by=APOLLYON_ACTOR)
        except AuthorityError as exc:
            print(f"blocked as designed: {exc}")

        print("\n== human records the decision ==")
        outcome = engine.record_review(
            rec.id, "approved", decided_by="Vacua",
            rationale="Evidence verified against MCLL ledger",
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
        task2 = engine2.set_evidence_status(task.id, "verified")
        print(f"evidence_status={task2.evidence_status} "
              f"(lifecycle still {task2.lifecycle})")

        engine2.ledger.verify()
        print("\nledger chain verified. demo complete.")


if __name__ == "__main__":
    main()
