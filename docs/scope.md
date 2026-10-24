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
  always pending human review.
- Review decisions recorded by a human actor label only; the engine
  cannot approve or reject its own recommendations; decisions are
  append-only.
- Append-only, hash-chained JSONL ledger; state rebuilt by replay;
  tampered or unsequenced files are detected and rejected.
- CLI (`apollyon task|recommend|review|ledger`) and a demo that runs with
  no model key, no network, and no external services.
- Standard-library test suite and GitHub Actions CI.

## Explicitly not implemented (by design)

- **No execution path.** Approving a recommendation records a decision in
  the ledger. Nothing is executed, deployed, or mutated operationally.
- **No authentication.** Actor names (including `Vacua`) are recorded
  labels, not verified identities. A database audit log is not
  tamper-proof evidence; an operator with file access can rewrite history.

## Proposed (design only — not in this build)

- SEEL, the independent host-level policy/enforcement boundary.
- The Ap-Con control spine, Recordkeeper canonical promotion path, and
  governed identity/permissions beyond this local ledger.
- Bounded parallel workers under one outward voice.
- QCore quantum lane, anomaly detection, and hybrid compute.
- Permanent hosted runtime for Apollyon (none exists as of this build).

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
