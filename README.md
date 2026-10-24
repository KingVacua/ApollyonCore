# Apollyon Core

A modular, auditable AI orchestration kernel for VacuaInterval systems.

Apollyon Core manages structured tasks, processing states, audit events,
and future AI/tool integrations.

## Initial principles

- Clear task lifecycle handling
- Explicit data schemas
- Audit-friendly event history
- Modular service boundaries
- Provider-agnostic AI integration
- Testable behavior

## Workflow kernel v0.1 (implemented)

A governed task engine with a strict authority split: **Apollyon
recommends, operators record decisions, nothing executes.**

- Tasks carry explicit boundaries: objective, scope, owner, stop
  condition, evidence references.
- Lifecycle (intake → orientation → committed → active → verification →
  maintenance → closed | stopped) is separate from evidence status
  (proposed / reported / verified / deployed / uncertain / conflict).
- Recommendations are submitted under one outward voice (`apollyon`) and
  stay pending until an operator records a review decision (an
  operator-labeled entry, not authenticated authority).
- Review recording rejects the engine's own reserved `apollyon` label —
  a label check only, not authenticated authority. Decisions are
  append-only; approving records a decision but executes nothing.
- All state lives in an append-only, hash-chained JSONL ledger that is
  verified on load and rebuilt by replay.

## Quick start

No model key, no network, no external services:

```bash
pip install .                        # or: PYTHONPATH=src python -m apollyon.cli
python examples/demo.py              # end-to-end demo
python -m unittest discover -s tests -v
```

CLI:

```bash
apollyon task create --objective "Ship register v0.2" --scope "docs only" \
  --owner "Vacua" --stop "reviewed or 2 cycles"
apollyon task advance task-0001 --to orientation
apollyon task status task-0001 --set reported
apollyon recommend task-0001 --summary "Promote QCore lane" --action "edit register"
apollyon review rec-0001 --decision approved --by "Vacua" --rationale "verified"
apollyon ledger --verify
```

## Repository layout

```
docs/scope.md          implemented vs proposed vs deferred (read this first)
docs/architecture.md   module map, authority model, event kinds
src/apollyon/          workflow kernel (models, engine, ledger, CLI)
src/session_mesh/      MCLL v0.1 session mesh (approved rule APR-MCLL-001)
tests/                 standard-library test suite
examples/demo.py       runnable end-to-end demo
```

## Boundaries

- An actor name is a recorded label, not authentication.
- The ledger is tamper-evident, not tamper-proof.
- No execution path exists in this package by design. Protected
  operational changes belong to a separate authority (SEEL — proposed,
  not installed).
- This build neither deploys nor verifies a permanent Apollyon runtime.

See `docs/scope.md` for the full implemented / proposed / deferred split.
