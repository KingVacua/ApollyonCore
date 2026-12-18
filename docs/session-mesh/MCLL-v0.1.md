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

## Engine hardening (2026-12-18)

- A missing ledger starts as an empty session. An existing empty, corrupt,
truncated, wrong-shape, unknown-field, invalid-record, duplicate-id, or
oversized ledger is refused with one plain `ValueError` naming the file.
The file is not rewritten on a failed load. The state file limit is
1 MiB (`MAX_STATE_BYTES`), checked on load and save.
- State writes use a same-folder temp file and atomic replace. A read-only
file or folder failure leaves the old bytes whole and keeps the in-memory
records and nodes unchanged. A failed load leaves the previous in-memory
state and the file unchanged. Symlinks are refused.
- Record ids, session ids, node ids, dependency/supersession ids, and
approval ids must be ASCII `[A-Za-z0-9._-]+`, at most 128 characters, and
not `.` or `..`. `source`, `text`, and `created_at` must be non-empty
strings. `kind` must be one of the documented kinds; `status` must be one
of the documented status labels. `canon` and `approved_rule` still require
an `approval_id`. `depends_on` and `supersedes` must be lists of valid ids.
- Duplicate record ids are refused on load and append. The same handoff
request delivered twice has the same id and is refused the second time;
it is never applied twice and never silently dropped.
- Determinism: `Record.created_at` is required and has no wall-clock
default. `handoff` accepts an optional `created_at`; when omitted it uses
the latest record timestamp, or `1970-01-01T00:00:00+00:00` for an empty
ledger. Saved nodes are sorted and record order is preserved. `allocate`
requires a non-negative integer limit and never evicts a unique unresolved
conflict. No set order, hash seed, random value, or wall clock affects the
saved bytes.
- Not in v0.1: there is no message or event batch API, no sender/recipient
fields, no self-addressed message transport, no sequence numbers, and no
delivery queue with gap or out-of-order handling. Those risks are not
applicable to this engine; a state file with one invalid record is refused
as a whole without changing the old state.
- The engine does not import a network module, read environment tokens, or
start threads.

## Change log
v0.1 proposal committed as c79b47b.
APR-MCLL-001: Vacua approved the engine and set the ledger path. No story-canon changes.
