# Architecture — Apollyon Workflow Kernel v0.1

## Module map

```
src/apollyon/
  models.py     Task, Recommendation, ReviewOutcome; Lifecycle and
                EvidenceStatus vocabularies; authority exceptions
  workflow.py   WorkflowEngine: validates and appends state changes;
                rebuilds state by replaying the ledger
  storage.py    Ledger: append-only JSONL with SHA-256 hash chain and
                chain verification
  cli.py        argparse CLI over the engine
```

Existing sibling module `src/session_mesh/` (MCLL v0.1, approved rule
APR-MCLL-001) is untouched and independent.

## Authority model

```
apollyon (engine)          operator label (recorded, not authenticated)
   |                              |
   | create task                  |
   | advance lifecycle            |
   | set evidence status          |
   | submit recommendation ---->  record decision (approve/reject)
   |                              |  recorded in ledger
   X rejected as reviewer label  X decision executes nothing
```

- One outward voice: every recommendation is issued as `apollyon`.
- Protected execution does not exist in this package; it belongs to a
  separate authority (SEEL proposal, uninstalled).

## Event kinds

| Event | Payload keys | Emitted by |
|---|---|---|
| task.created | id, objective, scope, owner, stop_condition, evidence_refs | engine |
| task.lifecycle.transition | task_id, from, to | engine |
| task.evidence_status.set | task_id, status, evidence_refs_added | engine |
| recommendation.submitted | id, task_id, summary, proposed_action, evidence_refs, submitted_by | engine |
| review.recorded | recommendation_id, decision, decided_by, rationale, evidence_refs | engine, on behalf of an operator label |

## Ledger integrity

Each event line contains `seq`, `kind`, `payload`, `timestamp`,
`prev_hash`, `event_hash`, where `event_hash = SHA-256(seq, kind, payload,
timestamp, prev_hash)`. Loading verifies sequence continuity, chain
linkage, and hashes; any mismatch raises and the ledger is rejected.

## State and input hardening

- A missing ledger is a fresh state for writes. An existing empty,
  corrupt, truncated, wrong-shape, or larger-than-1-MiB ledger or
  checkpoint is refused with a plain `ValueError` naming the file. The
  file is never rewritten on a failed load.
- Ledger and checkpoint writes use same-folder temp files and atomic
  replace. A read-only file or folder, or a failed checkpoint replace,
  leaves the old ledger and checkpoint whole. Board snapshots use the
  same atomic write and sorted JSON keys.
- Task and recommendation ids must be ASCII `[A-Za-z0-9._-]+`, at most
  128 characters, and not `.` or `..`. Slashes, backslashes, null bytes,
  unicode, and overlong ids are refused before any lookup or write.
- Ledger, checkpoint, and snapshot paths that are symlinks, or whose
  parent folder is a symlink, are refused. Symlinks are never followed.
- Workflow replay validates event payloads, duplicate ids, lifecycle
  transitions, evidence statuses, and review rules. A corrupt event
  rejects the load without deleting other valid ledger lines.
- Read-only commands (`task show`, `ledger`, `ledger --verify`) do not
  create folders, checkpoints, or any other file.

## CLI behavior

- Exit code `0` is success, including `--help`.
- Exit code `1` is a domain or state error (bad id, invalid transition,
  corrupt state file, read-only write failure).
- Exit code `2` is an argument error (bad subcommand, unknown flag,
  missing value).
- Errors print one plain `error: ...` line on stderr. Argument errors do
  not print an argparse usage dump, and no error prints a traceback.
- There is no `--json` CLI flag. The board snapshot is JSON with sorted
  keys.
