# Scope — Apollyon Workflow Kernel v0.1

This document separates what is **implemented** in this repository, what is
**proposed** (design only), and what is **deferred**. Per project rules,
assistant-authored specifications are not user-approved policy until Vacua
approves them.

The notes below were aligned to branch
`apollyon/ledger-checkpoint-and-board-export` on 2026-10-25. They do not
replace the constitution and they are not a deployment.

This branch has no recorded CI run. Do not read the list below as tested.

## Implemented on the branch

- Governed task records with explicit boundaries: objective, scope, owner,
  stop condition, evidence references.
- Workflow lifecycle with allowed transitions and terminal states
  (closed, stopped), including safe stop from any non-terminal state.
- Evidence/readiness status (proposed, reported, verified, deployed,
  uncertain, conflict) kept **separate** from lifecycle state.
- `set_evidence_status` refuses to leave `conflict`. That is an engine
  guard, not file protection. An operator who rewrites the ledger can
  still change history.
- `verified` or `deployed` with no evidence references is still recorded.
  The engine also appends `status.unwitnessed`. The board snapshot shows
  `witness: missing`. That mark is not a block.
- `ingest_inheritance` accepts a record only when `inheritance.judge`
  says it is worthy. Otherwise it appends `inheritance.quarantined` and
  does not change task status. It does not execute.
- Recommendations submitted under a single outward voice (`apollyon`),
  always pending operator review.
- Review decisions recorded under an operator label; review recording
  rejects the reserved `apollyon` label — a label check only, not
  authenticated authority. Decisions are append-only.
- Append-only, hash-chained JSONL ledger. Each append writes a sidecar
  checkpoint. A later load rejects a shorter or rewritten chain if that
  sidecar remains. Deleting the ledger and the sidecar together is not
  detectable here.
- A local network admission function. Incomplete records and unfamiliar
  destinations are denied. It does not open a socket.
- A local board snapshot. Binding to the Computer-task dashboard is
  `UNBOUND`.
- CLI (`apollyon task|recommend|review|ledger`) and a demo that runs with
  no model key, no network, and no external services. The CLI does not
  yet expose `ingest_inheritance`.
- A standard-library test suite and a GitHub Actions workflow exist in
  the repository. Neither has a recorded pass for this branch.

## Explicitly not implemented (by design)

- **No execution path.** Approving a recommendation records a decision in
  the ledger. Nothing is executed, deployed, or mutated operationally.
- **No authentication.** Actor names (including `Vacua`) are recorded
  labels, not verified identities.
- **No independent verification of status claims.** `verified` and
  `deployed` are assigned labels. The unwitnessed mark does not run tests
  or check a deployment.
- **No host network.** `socket_opened` stays false.

## Proposed (design only — not in this build)

- SEEL, the independent host-level policy/enforcement boundary.
- The Ap-Con control spine, Recordkeeper canonical promotion path, and
  governed identity/permissions beyond this local ledger.
- Bounded parallel workers under one outward voice.
- QCore quantum lane, anomaly detection, and hybrid compute.
- A permanent hosted runtime for Apollyon.
- A stricter rule that would refuse `verified` and `deployed` with no
  evidence references. That rule is not in this branch, because the
  existing status test still allows those labels.
- A pull-request check that rejects the heading "Implemented (tested)"
  until a recorded run exists. Drafted in session. Not added.

## Alignment with the Apollyon constitution (partial, by design)

This kernel does not enforce the constitution. Conflict can no longer be
overwritten through `set_evidence_status`. Canonical promotion and
independent enforcement are not implemented. Approving a recommendation
remains a ledger entry with no execution path.

## Deferred

- Binding this snapshot to the Computer-task Operations Board. The task
  page was not readable from the session that added the snapshot.
- Live LLM/model integration.
- Multi-tenant storage, remote access, and encryption at rest.
- CLI commands for inheritance intake and witness display.

## Provenance of this build

The kernel was placed in private `KingVacua/ApollyonCore` on 2026-10-24.
The checkpoint, inheritance gate, witness mark, and this scope alignment
were added on branch `apollyon/ledger-checkpoint-and-board-export`.
They are not merged to `main` by this note.
