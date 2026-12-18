# Timeline hardening audit

Scope: `timeline/server.py`, `timeline/smoke.py`, and `timeline/index.html`.
Tests: `tests/test_timeline_hardening.py` (real sockets on `127.0.0.1`, free
port, temp folders), plus existing `tests/test_timeline_access.py`.

| Risk | Check | Result |
| --- | --- | --- |
| Path traversal `/../`, `/..%2f`, `%2e%2e/`, backslash, absolute, null byte | Authenticated socket requests; server has no filesystem route and only returns the fixed page for `/` and `/index.html` | Checked — pass (plain 404; no outside bytes) |
| Double slashes (`//`, `///`, `//index.html`) | `BaseHTTPRequestHandler` normalizes a leading `//` to `/` before the WSGI app sees it | Fixed — raw target starting with `//` is rejected with plain `400` in `TimelineRequestHandler.parse_request` |
| Very long path | Request line over the wsgiref limit returned HTML `414` by default | Fixed — `send_error` maps `414` to plain `400`; shorter long paths return plain `404` |
| Missing file, directory path, dotfile, symlink outside served folder | Temp folder contains a dotfile, directory, and symlink to an outside secret; socket requests never return secret bytes | Checked — pass (plain 404; server never opens these paths) |
| Malformed requests: unknown method, bad HTTP version, empty request, garbage bytes, no headers, huge header block, oversized body on wrong method | Socket tests cover `POST`/`TRACE`, `HTTP/9.9`, empty/blank connections, binary garbage, headerless request, 70 KB header, and 100 KB body on `POST` | Fixed — default HTML error pages replaced with plain `400`/`431`/`505`; HTTP/0.9 garbage now gets a real status line; app returns plain `405`; no crash or hang |
| Idle client and thread leaks | One socket stays connected without sending; a normal request must still succeed and the idle socket must close | Fixed — `ThreadingMixIn` with daemon threads, `handle_error` quiet, and 1-second socket timeout in `TimelineRequestHandler.handle` |
| Query values: bad/non-numeric ids, repeated keys, very long value, missing/extra parameters | Socket requests to `/` with malformed/repeated/extra/long queries and to non-root routes | Checked — pass: queries on `/` are ignored (`200` fixed page); non-root routes are plain `404`; over-limit request line is plain `400`; no `500` or traceback |
| Page output escaping in HTML/script | Source audit: no `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval(`, or `new Function`; history uses `li.textContent`, status/stats use `textContent`, projects use `new Option` | Checked — pass: imported values stay text; malformed saved/imported JSON shows one plain status line and leaves existing records |
| Malformed JSON, invalid UTF-8, deep nesting, huge file, empty timeline file | Temp files with those contents requested via `/timeline.json`, `/data/...`, and direct names | Checked — pass: no server-side timeline-data route exists, every path is plain `404`, files are never read or leaked, and browser import is wrapped in `try`/`catch` |
| Default bind address | `DEFAULT_HOST`, `make_server()` default, CLI startup without `--host`, and smoke server binding | Fixed — default is `127.0.0.1`; CLI `--host` is opt-in and documented; smoke uses `127.0.0.1` and CI `timeline-smoke` runs it on localhost |
| Server writes outside temp folder; read-only served files unchanged | Snapshot temp folder files/modes and `timeline/index.html` before and after a bad request; server has no write path | Checked — pass |
| Unreadable/missing page file | Patch `PAGE` to a missing path and request `/` | Fixed — plain `503 Page unavailable` instead of an unhandled traceback |
| Request logging of arbitrary path/query values | Default wsgiref logging echoed very long paths to stderr | Fixed — request logging suppressed; no traceback or echoed values on stderr |

## Verification notes

- Unit tests pass locally with Python 3.12 (`PYTHONPATH=src python3 -m unittest discover -s tests -v`).
- The Playwright browser smoke test could not run locally because Playwright/Chromium is not installed in this workspace; the PR `timeline-smoke` CI job runs `timeline/smoke.py` against `127.0.0.1`.
