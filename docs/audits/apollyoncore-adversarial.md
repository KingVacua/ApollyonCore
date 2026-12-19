# ApollyonCore adversarial audit

Scope: `.github/workflows/ci.yml` (`timeline-smoke`), `timeline/smoke.py`,
`hooks/pre-push-audit.sh`, and the new `tests/test_adversarial.py`.
The browser tests use a fake Playwright module in the standard test suite;
the real Chromium run is the `timeline-smoke` CI job.

| Area | What was tried | Failure found | What changed |
|---|---|---|---|
| No browser | Fake `playwright.sync_api` raises `ImportError`, and fake `chromium.launch` raises the missing-executable error | Raw Python traceback and no plain error line | `timeline/smoke.py` catches import and launch errors and prints one `error:` line, exit 1 |
| Browser dies mid-test | Fake page raises `Target page, context or browser has been closed` after the guest check | Raw Python traceback and no plain error line | The smoke test catches browser/page errors, reports `browser closed during the test`, and exits 1 |
| Page never loads | Fake `page.goto` raises a navigation timeout | No navigation timeout was set (`Timeout 0ms` in the test), then a raw traceback | The smoke test sets page and navigation timeouts from `SMOKE_ACTION_TIMEOUT_MS` (default 30000) and prints one plain timeout line, exit 1 |
| Test hangs | Fake page sleeps forever; `SMOKE_TIMEOUT_SECONDS=1` | The test waited until the outer test timeout | A daemon watchdog writes one `error: browser test timed out after 1s` line and exits 1 |
| Report path missing or read-only | `SMOKE_REPORT` points into a missing folder or a read-only folder | Both runs exited 0 and wrote nothing | Report writing is required when `SMOKE_REPORT` is set; failure prints one `error: cannot write report` line, exit 1 |
| Screenshot path missing or read-only | `SMOKE_SCREENSHOT` points into a missing folder or a read-only folder | Both runs exited 0 and wrote nothing | Screenshot writing is required when `SMOKE_SCREENSHOT` is set; failure prints one `error: cannot write screenshot` line, exit 1 |
| Runner and version pins | Read the workflow, PyPI metadata, and Playwright release notes | `ubuntu-latest` is now Ubuntu 26.04; Playwright 1.56 does not support Chromium there | Kept `runs-on: ubuntu-24.04`, `python-version: '3.12'`, `playwright==1.56.0` and Chromium install; guard test fails if any pin changes |
| CI exit 0 with error text | Added a CI guard after the browser smoke command | A future script that prints `error:` and exits 0 would pass the job | The workflow checks `smoke-artifacts/smoke.log` for `^error:` even when the command exits 0; artifact directory failures print one plain error line; missing artifacts fail the upload step |
| Hostile file names | Hook tests commit files named `-rf.py`, `a b.py`, `$(touch PWNED).py`, `semi;colon.py`, `glob*.py`, `quote"name.py`, `back\slash.py`, and `line\nbreak.py` | Newline names were split by the old newline list; leading-dash names were passed as linter options | Changed file discovery to `git diff --name-only -z`, read names with NUL records, and pass `./`-prefixed paths to linters |
| Very large test output | Fake test prints 2,000,000 bytes plus 5,000 failure lines, and a separate single 2,000,000-byte line | The single huge line was echoed; output was unbounded | Step capture is capped at 1 MiB with a plain truncation marker, failure parsing stores at most 200 entries, and displayed lines are capped at 240 bytes |
| Non-UTF-8 bytes in a log | Fake test prints raw `0xff 0xfe 0x80`; hook mode receives a ref with raw `0xff` | Raw invalid bytes reached stdout and the JSON audit log | Captured output and audit log fields replace non-UTF-8/control bytes; summary rows keep valid UTF-8 only; the audit log stays valid JSON on one UTF-8 line per attempt |
| Step exits 0 while printing an error | Fake `make test` prints `ERROR: ...` and exits 0; fake `ruff` prints `error: ...` and exits 0; a passing unittest suite also prints an expected `error:` line | The hook recorded PASS for the first two and would have blocked the passing suite | `run_step` marks a zero exit with an error line as a failure unless the output has an explicit test-runner success summary (`Ran N tests ... OK` or pytest `N passed`); the passing suite with expected error text stays allowed |

## Pin proof

- `.github/workflows/ci.yml` pins the `timeline-smoke` job to
  `runs-on: ubuntu-24.04`, `python-version: '3.12'`, and
  `playwright==1.56.0`, then installs `chromium`.
- `playwright==1.56.0` exists on PyPI (8 release files), and the
  Playwright v1.56.0 release notes list Chromium 141.0.7390.37.
- Playwright v1.56.0 does not support Ubuntu 26.04; support for Ubuntu 26.04
  was added in Playwright 1.61.0 (microsoft/playwright PR #41025). GitHub's
  `ubuntu-latest` label moved to Ubuntu 26.04, so the image pin and browser
  pin must stay matched.
- `tests/test_adversarial.py::RepositoryGuardTest` asserts the image,
  Python version, Playwright version, Chromium install command, and this
  document's recorded pins. A change to either pin needs both the test and
  this document changed in the same commit, after checking Playwright's
  supported runners for the new version.

## Hook copy comparison

Before this audit, `hooks/pre-push-audit.sh` was byte-identical to the
canonical copy in `KingVacua/pre-push-audit` main
(sha256 `a7d80cfa796079f9db4da580a657c0f9c15b561d5d0ff98ecc4be67843c2fbe5`).
This audit makes the ApollyonCore copy stricter in the input/output rules
above, so the stricter copy is promoted into `KingVacua/pre-push-audit`
rather than reverted or dropped. No contract file was changed.

## Local evidence

- First adversarial run on the old code: 19 tests ran; 13 failed and 5 errored
  (only the multiple-failure-lines case passed). Separate single huge-line and
  passing-suite-with-expected-error-line cases also failed on the old code.
- After the fixes: the 21 adversarial tests pass, and the full local suite
  passes 143 tests with `PYTHONPATH=src python3 -m unittest discover -s tests -q`.
- `bash -n hooks/pre-push-audit.sh` passes. The canonical hook test group
  (`test_pre_push_hook`, `test_hook_conflict_separator`,
  `test_hook_convergence`, `test_check_hook_drift`) passes 46 tests against
  the stricter copy.
- The Playwright browser itself is not installed in this workspace; the real
  Chromium run is the `timeline-smoke` CI job.

## Rules for whoever edits this repo next

1. A browser smoke failure must print exactly one plain `error:` line and
   exit nonzero. Never let a traceback or a zero exit hide a browser, page,
   assertion, report, or screenshot failure.
2. Keep a finite per-action timeout and the whole-test watchdog. Any new
   browser step must inherit the timeouts and have a test in
   `tests/test_adversarial.py`.
3. If `SMOKE_REPORT` or `SMOKE_SCREENSHOT` is set, the path must be writable.
   Do not silently skip a missing or read-only path; fail plainly.
4. Keep `timeline-smoke` on `ubuntu-24.04` with `playwright==1.56.0`
   (Chromium 141.0.7390.37). Change either pin only as a recorded step with the
   guard test and this document updated together.
5. Keep `set -euo pipefail` on CI shell steps and keep the post-run check for
   `^error:` in `smoke-artifacts/smoke.log`. Prepare `smoke-artifacts` with a
   plain error line, and keep `if-no-files-found: error` on the artifact
   upload.
6. Treat browser output and logs as untrusted text: bound captured output,
   sanitize invalid bytes, and keep the audit log JSON on one valid UTF-8 line
   per attempt.
7. Keep the hook's NUL-separated changed-file list and `./` path prefix. Never
   switch back to newline-separated file lists or pass a git file name that
   starts with `-` directly to a linter.
8. A step that exits 0 while printing an error line must still block the
   push unless a passing test runner prints its own success summary for
   expected error diagnostics. Keep the `exited 0 but printed an error` and
   `passing test suite with expected error line` tests.
9. Keep this copy identical to canonical `KingVacua/pre-push-audit`. If a
   local hardening makes this copy stricter, promote that copy into canonical;
   never drop it to remove drift.
