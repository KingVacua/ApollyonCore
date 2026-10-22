# MCLL Session Mesh v0.1
Status: approved_rule
Approval: APR-MCLL-001
Approved by: Vacua
Approved at: 2026-10-22
Engine ID: BOV-ENG-MCLL-001
Logical session: LS-VACUA-001
Ledger path: data/session-mesh/LS-VACUA-001.json
Repo: KingVacua/ApollyonCore
Owner: VacuaInterval / Apollyon

## Purpose
Make separate chat windows behave as one logical session by reading and appending one durable ledger. This file does not synchronize sessions by itself. A session that does not load the ledger is outside the mesh.

## Hard limits
- Do not invent missing story canon.
- Do not promote a proposal, summary, or handoff into canon without an approval record.
- Do not claim inaccessible memory, background monitoring, or cross-session sync.
- Do not drop a unique unresolved conflict to save space.
- Story changes still need an established cause.
- This approval covers the engine and ledger path only. It does not approve story canon.

## Status labels
canon | approved_rule | proposal | experiment | open_question | superseded | conflict

## Record
Required: id, kind, status, text, source, created_at, session_id.
Optional: depends_on, supersedes, hash, approval_id.
Kinds: canon_fact, rule, handoff, decision, conflict, asset, scene, prompt, signal.

## Operators
1. Load: read data/session-mesh/LS-VACUA-001.json, rebuild indexes, mark this window as a node of LS-VACUA-001.
2. Append: new records only. Never rewrite history. Supersede by a new record.
3. Gate: a write that changes canon requires status=canon and an approval id.
4. Contradict: same subject, incompatible claims, neither superseded -> conflict, unresolved.
5. Allocate: rank by status weight, unresolved dependency, recency, and uniqueness. Evict duplicates and superseded copies first.
6. Handoff: completed work, changes, sources, proposals, affected assets, blockers, next actions. No duplicated canon.

## Memory weights
conflict 100, canon 80, approved_rule 70, open_question 50, proposal 20, experiment 10, superseded 0.

## Change log
v0.1 proposal committed as c79b47b.
APR-MCLL-001: Vacua approved the engine and set the ledger path. No story-canon changes.
