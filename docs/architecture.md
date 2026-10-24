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
   X cannot decide own rec        X decision executes nothing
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
