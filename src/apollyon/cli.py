"""Command line interface for the Apollyon workflow engine v0.1.

No external services required. All state is local ledger JSON.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from apollyon.models import (
    AuthorityError,
    EvidenceStatus,
    InvalidTransition,
    validate_identifier,
)
from apollyon.workflow import APOLLYON_ACTOR, DEFAULT_LEDGER_PATH, WorkflowEngine


class _PlainArgumentParser(argparse.ArgumentParser):
    """Print one plain error line instead of argparse usage plus exit."""

    def error(self, message: str) -> None:
        text = " ".join(str(message).splitlines()).strip()
        if len(text) > 300:
            text = text[:297] + "..."
        print(f"error: {text}", file=sys.stderr)
        raise SystemExit(2)


def _build_parser() -> argparse.ArgumentParser:
    parser = _PlainArgumentParser(
        prog="apollyon",
        description="Apollyon governed workflow engine v0.1 (local, "
                    "recommendation-only; operator-labeled review "
                    "decisions recorded, nothing executed).",
    )
    parser.add_argument(
        "--ledger",
        default=DEFAULT_LEDGER_PATH,
        help=f"ledger path (default: {DEFAULT_LEDGER_PATH})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    task = sub.add_parser("task", help="task operations")
    task_sub = task.add_subparsers(dest="task_command", required=True)

    task_new = task_sub.add_parser("create", help="create a governed task")
    task_new.add_argument("--objective", required=True)
    task_new.add_argument("--scope", required=True)
    task_new.add_argument("--owner", required=True)
    task_new.add_argument("--stop", required=True, dest="stop_condition")
    task_new.add_argument("--evidence-ref", action="append", default=[])

    task_show = task_sub.add_parser("show", help="show a task")
    task_show.add_argument("task_id")

    task_adv = task_sub.add_parser("advance", help="advance lifecycle state")
    task_adv.add_argument("task_id")
    task_adv.add_argument("--to", required=True, dest="to_state")

    task_stat = task_sub.add_parser("status", help="set evidence status")
    task_stat.add_argument("task_id")
    task_stat.add_argument("--set", required=True, dest="status")

    rec = sub.add_parser("recommend", help="submit a recommendation for review")
    rec.add_argument("task_id")
    rec.add_argument("--summary", required=True)
    rec.add_argument("--action", required=True, dest="proposed_action")
    rec.add_argument("--evidence-ref", action="append", default=[])

    review = sub.add_parser("review", help="record a human review decision")
    review.add_argument("recommendation_id")
    review.add_argument(
        "--decision", required=True, choices=["approved", "rejected"]
    )
    review.add_argument("--by", required=True, help="human operator label")
    review.add_argument("--rationale", default="")
    review.add_argument("--evidence-ref", action="append", default=[])

    ledger = sub.add_parser("ledger", help="print the ledger")
    ledger.add_argument("--verify", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2

    try:
        engine = WorkflowEngine(args.ledger)
        if args.command == "task":
            return _run_task(engine, args)
        if args.command == "recommend":
            rec = engine.submit_recommendation(
                args.task_id,
                summary=args.summary,
                proposed_action=args.proposed_action,
                evidence_refs=args.evidence_ref,
            )
            print(f"submitted {rec.id} (pending human review)")
            return 0
        if args.command == "review":
            outcome = engine.record_review(
                args.recommendation_id,
                decision=args.decision,
                decided_by=args.by,
                rationale=args.rationale,
                evidence_refs=args.evidence_ref,
            )
            print(
                f"{outcome.decision} {outcome.recommendation_id} "
                f"by {outcome.decided_by}"
            )
            return 0
        if args.command == "ledger":
            if not Path(args.ledger).exists():
                print(
                    f"error: ledger file not found: {args.ledger}",
                    file=sys.stderr,
                )
                return 1
            for event in engine.ledger.events():
                print(
                    f"[{event.seq:04d}] {event.timestamp} "
                    f"{event.kind} {event.payload}"
                )
            if args.verify:
                engine.ledger.verify()
                print("ledger chain verified")
            return 0
    except (
        InvalidTransition,
        AuthorityError,
        ValueError,
        OSError,
        KeyError,
        TypeError,
    ) as exc:
        message = " ".join(str(exc).splitlines()).strip()
        if not message:
            message = exc.__class__.__name__
        print(f"error: {message}", file=sys.stderr)
        return 1
    return 0


def _run_task(engine: WorkflowEngine, args: argparse.Namespace) -> int:
    if args.task_command == "create":
        task = engine.create_task(
            objective=args.objective,
            scope=args.scope,
            owner=args.owner,
            stop_condition=args.stop_condition,
            evidence_refs=args.evidence_ref,
        )
        print(f"created {task.id} [{task.lifecycle}]")
        return 0
    if args.task_command == "show":
        validate_identifier("task id", args.task_id)
        task = engine.tasks.get(args.task_id)
        if task is None:
            print(f"error: unknown task: {args.task_id}", file=sys.stderr)
            return 1
        recs = [
            r for r in engine.recommendations.values()
            if r.task_id == task.id
        ]
        print(f"{task.id}  lifecycle={task.lifecycle}  "
              f"evidence_status={task.evidence_status}")
        print(f"objective: {task.objective}")
        print(f"scope: {task.scope or '(unspecified)'}")
        print(f"owner: {task.owner}")
        print(f"stop condition: {task.stop_condition}")
        print(f"evidence refs: {task.evidence_refs or '[]'}")
        print("recommendations:")
        if not recs:
            print("  (none)")
        for r in recs:
            print(f"  {r.id} [{r.decision}] {r.summary}")
        return 0
    if args.task_command == "advance":
        task = engine.advance_lifecycle(args.task_id, args.to_state)
        print(f"{task.id} lifecycle -> {task.lifecycle}")
        return 0
    if args.task_command == "status":
        task = engine.set_evidence_status(args.task_id, args.status)
        print(f"{task.id} evidence_status -> {task.evidence_status}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
