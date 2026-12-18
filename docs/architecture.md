# Architecture — Apollyon Workflow Kernel v0.1

## Module map

```
src/apollyon/
  models.py     Task, Recommendation, ReviewOutcome; Lifecycle and
                EvidenceStatus vocabularies; authority exceptions
  workflow.py   WorkflowEngine: validates and appends state changes;
                rebuilds state by replaying the ledger
  inheritance.py Worthy-inheritance gate (judge)
  proposed.py   Proposed component vocabulary and fresh snapshot builder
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

## Rule and model hardening

- `inheritance.judge` accepts only `source_ref`, `claim`, `trust_class`,
  `effects`, `status`, and optional `evidence_refs`. Missing, null, or
  blank source, claim, or trust class still returns a quarantine result
  with the documented reason. Wrong types, unknown fields, overlong
  values, non-ASCII text, and control characters raise one plain
  `ValueError` naming the field. Effects must be a list of non-empty
  strings; rogue effects are sorted. The input map is never changed.
- `Task`, `Recommendation`, and `ReviewOutcome` validate ids with the
  storage rule (`[A-Za-z0-9._-]+`, max 128, not `.` or `..`). Text fields
  are single-line ASCII, at most 4096 characters, and required fields
  cannot be blank. `evidence_refs` must be a list of non-empty ASCII
  strings and is copied into a new list. Lifecycle, evidence status, and
  review decision values must be in their documented vocabularies.
  Missing required fields and unknown keyword fields raise one plain
  `ValueError` naming the field.
- Rule and model functions do not read the wall clock, files, random
  values, or the network. `Task`, `Recommendation`, and `ReviewOutcome`
  default timestamps to an empty string; `WorkflowEngine` supplies UTC
  timestamps when it records new state. `Task.touch` uses an explicit
  timestamp or the latest stored timestamp, never the wall clock.
- `proposed.component_record` returns fresh nested dictionaries on every
  call. Mutating the result or the public `COMPONENTS` map does not change
  later snapshots. It accepts no input fields; extra arguments are refused
  with a plain `ValueError`.
- Not applicable in these rule modules: duplicate record ids, self-
  inheritance, and inheritance cycles or diamonds. `judge` accepts one
  record with no id or parent/ancestor relation; unknown relation fields
  such as `id`, `parent`, or `ancestors` are refused. Duplicate task and
  recommendation ids remain enforced by `WorkflowEngine`. These modules
  also have no integer field, so a boolean-as-integer case does not apply.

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
