# Scope — Apollyon Workflow Kernel v0.1

This document separates what is **implemented** in this repository, what is
**proposed** (design only), and what is **deferred**. Per project rules,
assistant-authored specifications are not user-approved policy until Vacua
approves them.

## Implemented (tested)

- Governed task records with explicit boundaries: objective, scope, owner,
  stop condition, evidence references.
- Workflow lifecycle with allowed transitions and terminal states
  (closed, stopped), including safe stop from any non-terminal state.
- Evidence/readiness status (proposed, reported, verified, deployed,
  uncertain, conflict) kept **separate** from lifecycle state.
- Recommendations submitted under a single outward voice (`apollyon`),
  always pending operator review.
- Review decisions recorded under an operator label; review recording
  rejects the reserved `apollyon` label — a label check only, not
  authenticated authority. Decisions are append-only.
- Append-only, hash-chained JSONL ledger; state rebuilt by replay;
  tampered, unsequenced, or externally modified files are detected and
  rejected, including at append time. Detection covers on-disk changes
  since the current instance loaded; a fresh instance cannot detect
  removal of a complete trailing event without an independently
  retained checkpoint.
- CLI (`apollyon task|recommend|review|ledger`) and a demo that runs with
  no model key, no network, and no external services.
- Standard-library test suite and GitHub Actions CI.

## Explicitly not implemented (by design)

- **No execution path.** Approving a recommendation records a decision in
  the ledger. Nothing is executed, deployed, or mutated operationally.
- **No authentication.** Actor names (including `Vacua`) are recorded
  labels, not verified identities. Review recording is operator-labeled
  only — the engine blocks its own reserved name and nothing more. A
  database audit log is not tamper-proof evidence; an operator with file
  access can rewrite history.
- **No independent verification of status claims.** `verified` and
  `deployed` are assigned labels recorded in the ledger; this engine does
  not itself run tests or check deployments.

## Proposed (design only — not in this build)

- SEEL, the independent host-level policy/enforcement boundary.
- The Ap-Con control spine, Recordkeeper canonical promotion path, and
  governed identity/permissions beyond this local ledger.
- Bounded parallel workers under one outward voice.
- QCore quantum lane, anomaly detection, and hybrid compute.
- A permanent hosted runtime for Apollyon: this change neither deploys
  nor verifies a permanent runtime.

## Alignment with the Apollyon constitution (partial, by design)

This kernel does not enforce the constitution — it is consistent with some
of its boundaries as a matter of structure: no silent mutation (all state
changes are ledger events), and review recording rejects the engine's own
reserved `apollyon` label. That rejection is a label check only: it does
not authenticate authority or prevent another operator label from being
supplied. Conflict quarantine, canonical promotion (Ap-Con + Recordkeeper
path), and independent enforcement are **not implemented in this slice**
— the `conflict` status is an assigned label that nothing prevents an
operator from overwriting, and approving a recommendation remains a
ledger entry with no execution path.

## Deferred

- Operations Board dashboard integration.
- Live LLM/model integration (existing prototypes required a user-supplied
  provider key; that is out of scope here).
- Multi-tenant storage, remote/multi-user access, encryption at rest.

## Provenance of this build

Built in a Perplexity Computer session on 2026-10-24 at Vacua's request
("start building my Apollyon project in github"), placed in the existing
private `KingVacua/ApollyonCore` repository. Sources for the design
constraints are the user's governed project records (knowledge wiki:
Apollyon, Apollyon Workflow and Operations, SEEL, Operations Board).
