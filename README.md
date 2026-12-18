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
- State files are size-bounded (1 MiB), shape-checked, and written
  atomically. A corrupt or read-only state file fails with one plain
  `error:` line and leaves the old bytes whole. Symlinks are refused.
- Task and recommendation ids are limited to ASCII `[A-Za-z0-9._-]+`
  (max 128 characters, not `.` or `..`).
- CLI exit codes: `0` success or `--help`, `1` domain/state error, `2`
  argument error. Argument errors print one plain line, not a usage dump.
  Read-only commands never create or change files.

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

## Timeline server (local)

`timeline/server.py` serves the browser-local timeline page and locks access
with Basic auth. It binds to **`127.0.0.1` by default**; use `--host` only when
you explicitly need another interface (for example `--host 0.0.0.0` behind a
TLS reverse proxy). It writes no files.

```bash
TIMELINE_USER=operator TIMELINE_PASSWORD='at-least-24-characters-long' \
  python timeline/server.py --port 8000
# add --host 0.0.0.0 only when an explicit external bind is required
```

- `GET`/`HEAD` `/` and `/index.html` serve only the fixed `timeline/index.html`.
- `GET /healthz` reports readiness without requiring auth or revealing the page.
- Every other path returns a plain `404`; double-slash targets and malformed
  requests return plain `4xx`/`5xx` text without tracebacks. Idle sockets time
  out after one second and request threads are daemons.
- Query parameters are ignored on `/`; there is no JSON, range, or timeline-data
  route. Timeline events stay in browser `localStorage`, and imported JSON is
  validated inside `try`/`catch` and rendered with `textContent`/`new Option`.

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
