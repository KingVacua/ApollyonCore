"""Authenticated browser smoke test for the local Timeline page.

The test talks only to 127.0.0.1. Any failure prints one plain ``error:`` line
and exits 1. Optional environment variables:

``SMOKE_REPORT``            path for a small JSON report (must be writable)
``SMOKE_SCREENSHOT``        path for a screenshot (must be writable)
``SMOKE_ACTION_TIMEOUT_MS`` per-action browser timeout (default 30000)
``SMOKE_TIMEOUT_SECONDS``   whole-test watchdog timeout (default 120)
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from threading import Thread
from unittest.mock import patch

DEFAULT_ACTION_TIMEOUT_MS = 30000
DEFAULT_TEST_TIMEOUT_SECONDS = 120
MAX_ERROR_CHARS = 500


class SmokeError(Exception):
    pass


def _env_int(name, default, minimum=1, maximum=None):
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SmokeError(f"{name} must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        if maximum is None:
            raise SmokeError(f"{name} must be at least {minimum}")
        raise SmokeError(f"{name} must be between {minimum} and {maximum}")
    return value


def _one_line(value, limit=MAX_ERROR_CHARS):
    text = str(value)
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text or "unknown error"


def _fail(message):
    print(f"error: {_one_line(message)}", file=sys.stderr)
    return 1


def _start_watchdog(seconds):
    expired = threading.Event()

    def watch():
        if not expired.wait(seconds):
            os.write(2, f"error: browser test timed out after {seconds}s\n".encode("utf-8"))
            os._exit(1)

    threading.Thread(target=watch, daemon=True).start()
    return expired


def _describe_exception(exc):
    text = str(exc)
    low = text.lower()
    name = type(exc).__name__.lower()
    if "executable doesn't exist" in low or "executable does not exist" in low:
        return "browser executable is missing; run: python -m playwright install chromium"
    if "closed" in low or "crashed" in low:
        return f"browser closed during the test: {text}"
    if isinstance(exc, TimeoutError) or "timeout" in name or "timeout" in low or "timed out" in low:
        return f"page did not load or respond in time: {text}"
    if isinstance(exc, ImportError) or name == "importerror":
        return f"Playwright is not installed: {text}"
    if isinstance(exc, AssertionError):
        return f"browser check failed: {text}"
    return f"browser test failed: {text}"


def _write_report(path, data):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, sort_keys=True)
            handle.write("\n")
    except OSError as exc:
        raise SmokeError(f"cannot write report: {exc}")


def _take_screenshot(page, path):
    try:
        page.screenshot(path=path)
    except Exception as exc:
        low = str(exc).lower()
        if "closed" in low or "crashed" in low:
            raise SmokeError(_describe_exception(exc))
        raise SmokeError(f"cannot write screenshot: {exc}")


def _run_smoke(report_path, screenshot_path, action_timeout_ms):
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as exc:
        raise SmokeError(f"Playwright is not installed: {exc}")

    from server import application, make_server

    user = "smoke-user"
    password = "local-smoke-test-only-not-a-secret"
    with patch.dict(os.environ, {"TIMELINE_USER": user, "TIMELINE_PASSWORD": password}):
        with make_server("127.0.0.1", 0, application) as httpd:
            worker = Thread(target=httpd.serve_forever, daemon=True)
            worker.start()
            try:
                url = f"http://127.0.0.1:{httpd.server_port}/"
                try:
                    with sync_playwright() as p:
                        browser = p.chromium.launch()
                        try:
                            guest = browser.new_page()
                            response = guest.request.get(url)
                            assert response.status == 401, response.status
                            assert response.headers["www-authenticate"].startswith("Basic ")
                            assert "<html" not in response.text()
                            guest.close()
                            page = browser.new_page(
                                http_credentials={"username": user, "password": password}
                            )
                            page.set_default_timeout(action_timeout_ms)
                            page.set_default_navigation_timeout(action_timeout_ms)
                            errors = []
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            assert page.goto(url, wait_until="load").status == 200
                            expect(page.get_by_role("heading", name="Apollyon Timeline")).to_be_visible()
                            for kind, note in [
                                ("interaction", "First touch"),
                                ("milestone achieved", "Smoke milestone"),
                            ]:
                                page.locator("#project").fill("Smoke project")
                                page.locator("#kind").select_option(kind)
                                page.locator("#note").fill(note)
                                page.get_by_role("button", name="Log event").click()
                            page.reload(wait_until="load")
                            expect(page.locator("#stats")).to_contain_text("Sessions: 1")
                            expect(page.locator("#stats")).to_contain_text("Interactions: 1")
                            expect(page.locator("#stats")).to_contain_text("Milestones achieved: 1")
                            page.locator("#filter").select_option("Smoke project")
                            page.locator("#type").select_option("milestone achieved")
                            expect(page.locator("#history li")).to_have_count(1)
                            expect(page.locator("#history li")).to_contain_text("Smoke milestone")
                            assert not errors, errors
                            if screenshot_path:
                                _take_screenshot(page, screenshot_path)
                        finally:
                            try:
                                browser.close()
                            except Exception:
                                pass
                except SmokeError:
                    raise
                except Exception as exc:
                    raise SmokeError(_describe_exception(exc))
                if report_path:
                    _write_report(report_path, {"status": "passed", "url": url})
            finally:
                httpd.shutdown()
                worker.join()


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv:
        return _fail("usage: timeline/smoke.py")
    try:
        action_timeout_ms = _env_int(
            "SMOKE_ACTION_TIMEOUT_MS", DEFAULT_ACTION_TIMEOUT_MS, 1, 300000
        )
        timeout_seconds = _env_int(
            "SMOKE_TIMEOUT_SECONDS", DEFAULT_TEST_TIMEOUT_SECONDS, 1, 600
        )
    except SmokeError as exc:
        return _fail(exc)
    report_path = os.getenv("SMOKE_REPORT") or None
    screenshot_path = os.getenv("SMOKE_SCREENSHOT") or None
    expired = _start_watchdog(timeout_seconds)
    try:
        _run_smoke(report_path, screenshot_path, action_timeout_ms)
    except SmokeError as exc:
        return _fail(exc)
    except KeyboardInterrupt:
        return _fail("interrupted")
    except Exception as exc:
        return _fail(_describe_exception(exc))
    finally:
        expired.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
