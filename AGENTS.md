# AGENTS.md - KingVacua/ApollyonCore

## Process rules

- Work on a branch; never commit to `main`.
- Open a pull request; merge only when every job passed (green). Never merge red.
- Never weaken, skip or remove a check, a guard or a gate count.
- Leave deploy workflows, other workflows and branch protection alone unless the task names them.
- This repository has no `plans/knowledge/ci-causes.md`; record a CI cause in the pull request description and in `README.md` when a check changes.
- Change a generated file at its source only.
- No bypass, no token in argv, no force-push, no `--no-verify` in CI, no `|| true` on a push.

## Local checks before push

- Tests: `make test` (runs `PYTHONPATH=src python3 -m unittest discover -s tests -v`).
- README quick check: `python3 -m unittest discover -s tests -v` with `PYTHONPATH=src`.
- Audit gates: `bash hooks/pre-push-audit.sh --check`.

## When a job fails

- Read the failing job log (Actions -> the red job), reproduce locally with `make test` or the audit gate, fix the cause, never silence the job, then push and wait for every job to pass.
- `pre-push audit` is the server-side copy of the local audit gates; `timeline-smoke` runs the timeline smoke job; `test (3.10)`, `test (3.11)` and `test (3.12)` run the unit tests on each Python.

## Required checks on main

- `test (3.10)`, `test (3.11)`, `test (3.12)`, `timeline-smoke`, `audit`.
