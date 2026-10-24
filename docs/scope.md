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
- Review decisions recorded under an operator label that is not the
  engine's reserved name; labels are recorded, not authenticated. The
  engine cannot approve or reject its own recommendations; decisions
  are append-only.
- Append-only, hash-chained JSONL ledger; state rebuilt by replay;
  tampered or unsequenced files are detected and rejected.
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

## Alignment with the Apollyon constitution

This kernel is consistent with the constitutional boundaries recorded in
the Apollyon Finalization Brief: no silent mutation (all state changes are
ledger events), no unverified self-promotion (the engine cannot decide
its own recommendations), conflict kept out of stable state by design
(`conflict` status exists to route to correction), and no action against
protected state (no execution path exists). Canonical promotion beyond
this local ledger (Ap-Con + Recordkeeper path) remains a proposal.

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
