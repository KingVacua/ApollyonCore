"""Adversarial tests for ApollyonCore browser tests, pins, and hook I/O.

These tests use only the Python standard library. They run the real
``timeline/smoke.py`` against a fake Playwright module and the real
``hooks/pre-push-audit.sh`` in small temporary Git repositories.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SMOKE = ROOT / "timeline" / "smoke.py"
HOOK = ROOT / "hooks" / "pre-push-audit.sh"
CI = ROOT / ".github" / "workflows" / "ci.yml"
AUDIT_DOC = ROOT / "docs" / "audits" / "apollyoncore-adversarial.md"

FAKE_SYNC_API = r'''
import os
import time

MODE = os.getenv("FAKE_MODE", "ok")

if MODE == "missing_playwright":
    raise ImportError("No module named 'playwright'")


class FakeError(Exception):
    pass


class FakeTimeoutError(FakeError):
    pass


class Response:
    def __init__(self, status, headers=None, text=""):
        self.status = status
        self.headers = headers or {}
        self._text = text

    def text(self):
        return self._text


class Request:
    def get(self, url):
        return Response(401, {"www-authenticate": 'Basic realm="Apollyon Timeline"'},
                        "Authentication required")


class Locator:
    def __init__(self, page, selector):
        self.page = page
        self.selector = selector

    def fill(self, value):
        self.page.check_alive()

    def select_option(self, value):
        self.page.check_alive()

    def click(self):
        self.page.check_alive()


class Page:
    def __init__(self, browser, authed):
        self.browser = browser
        self.authed = authed
        self.request = Request()
        self.default_timeout = None
        self.nav_timeout = None
        self.alive = True

    def _record_timeout(self, kind, ms):
        path = os.getenv("FAKE_TIMEOUT_LOG")
        if path:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(f"{kind}={ms}\n")

    def set_default_timeout(self, ms):
        self.default_timeout = ms
        self._record_timeout("timeout", ms)

    def set_default_navigation_timeout(self, ms):
        self.nav_timeout = ms
        self._record_timeout("navigation", ms)

    def check_alive(self):
        if MODE == "die" or not self.alive:
            raise FakeError("Target page, context or browser has been closed")

    def on(self, event, callback):
        self.check_alive()

    def goto(self, url, wait_until=None):
        if not self.authed:
            return Response(200, {}, "<html></html>")
        if MODE == "never_load":
            raise FakeTimeoutError("Page.goto: Timeout %dms exceeded." % (self.nav_timeout or 0))
        if MODE == "hang":
            time.sleep(30)
        self.check_alive()
        return Response(200, {}, "")

    def reload(self, wait_until=None):
        return self.goto("", wait_until=wait_until)

    def locator(self, selector):
        return Locator(self, selector)

    def get_by_role(self, role, name=None):
        return Locator(self, f"role={role}:{name}")

    def screenshot(self, path=None):
        self.check_alive()
        with open(path, "wb") as handle:
            handle.write(b"PNG")

    def close(self):
        self.alive = False


class Browser:
    def new_page(self, http_credentials=None):
        return Page(self, authed=http_credentials is not None)

    def close(self):
        pass


class Chromium:
    def launch(self):
        if MODE == "missing_browser":
            raise FakeError("BrowserType.launch: Executable doesn't exist at /fake/chromium")
        if MODE == "launch_hang":
            time.sleep(30)
        return Browser()


class Playwright:
    def __init__(self):
        self.chromium = Chromium()


class Context:
    def __enter__(self):
        return Playwright()

    def __exit__(self, *args):
        return False


def sync_playwright():
    return Context()


class Expect:
    def __init__(self, target):
        self.target = target

    def to_be_visible(self):
        return None

    def to_contain_text(self, value):
        return None

    def to_have_count(self, value):
        return None


def expect(target):
    return Expect(target)
'''


class SmokeAdversarialTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="apollyon-smoke-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fake_root = self.tmp / "fake"
        package = self.fake_root / "playwright"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "sync_api.py").write_text(FAKE_SYNC_API, encoding="utf-8")

    def run_smoke(self, mode: str = "ok", extra_env: dict | None = None,
                  timeout: float = 15):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(self.fake_root)
        env["FAKE_MODE"] = mode
        for key in ("SMOKE_REPORT", "SMOKE_SCREENSHOT", "SMOKE_TIMEOUT_SECONDS",
                    "SMOKE_ACTION_TIMEOUT_MS", "FAKE_TIMEOUT_LOG"):
            env.pop(key, None)
        if extra_env:
            env.update({key: str(value) for key, value in extra_env.items()})
        return subprocess.run(
            [sys.executable, "-u", str(SMOKE)],
            cwd=self.tmp,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )

    def decode(self, proc):
        return proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")

    def assert_plain_failure(self, proc, needle: str | None = None) -> str:
        out, err = self.decode(proc)
        combined = out + err
        self.assertNotEqual(proc.returncode, 0, combined)
        self.assertNotIn("Traceback", combined)
        lines = [line for line in err.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, f"expected one error line, got: {err!r}")
        self.assertTrue(lines[0].startswith("error: "), lines[0])
        if needle:
            self.assertIn(needle.lower(), lines[0].lower())
        return lines[0]

    def read_only_dir(self) -> Path:
        path = self.tmp / "read-only"
        path.mkdir()
        path.chmod(0o555)
        self.addCleanup(path.chmod, 0o755)
        return path

    def test_missing_playwright_is_one_plain_error_and_fails(self) -> None:
        proc = self.run_smoke(mode="missing_playwright")
        self.assert_plain_failure(proc, "playwright")

    def test_missing_browser_is_one_plain_error_and_fails(self) -> None:
        proc = self.run_smoke(mode="missing_browser")
        self.assert_plain_failure(proc, "browser")

    def test_browser_dying_mid_test_is_one_plain_error_and_fails(self) -> None:
        proc = self.run_smoke(mode="die")
        self.assert_plain_failure(proc, "closed")

    def test_page_that_never_loads_uses_action_timeout_and_fails_plainly(self) -> None:
        proc = self.run_smoke(mode="never_load", extra_env={"SMOKE_ACTION_TIMEOUT_MS": "4321"})
        line = self.assert_plain_failure(proc, "4321")
        self.assertIn("timeout", line.lower())

    def test_hanging_test_is_stopped_by_watchdog_with_one_plain_error(self) -> None:
        start = time.monotonic()
        proc = self.run_smoke(mode="hang", extra_env={"SMOKE_TIMEOUT_SECONDS": "1"},
                              timeout=8)
        elapsed = time.monotonic() - start
        line = self.assert_plain_failure(proc, "timed out")
        self.assertIn("1s", line)
        self.assertLess(elapsed, 6)

    def test_missing_report_path_is_one_plain_error_and_fails(self) -> None:
        missing = self.tmp / "missing-dir" / "report.json"
        proc = self.run_smoke(extra_env={"SMOKE_REPORT": missing})
        self.assert_plain_failure(proc, "report")
        self.assertFalse(missing.exists())

    def test_read_only_report_path_is_one_plain_error_and_fails(self) -> None:
        target = self.read_only_dir() / "report.json"
        proc = self.run_smoke(extra_env={"SMOKE_REPORT": target})
        self.assert_plain_failure(proc, "report")
        self.assertFalse(target.exists())

    def test_missing_screenshot_path_is_one_plain_error_and_fails(self) -> None:
        missing = self.tmp / "missing-shots" / "shot.png"
        proc = self.run_smoke(extra_env={"SMOKE_SCREENSHOT": missing})
        self.assert_plain_failure(proc, "screenshot")
        self.assertFalse(missing.exists())

    def test_read_only_screenshot_path_is_one_plain_error_and_fails(self) -> None:
        target = self.read_only_dir() / "shot.png"
        proc = self.run_smoke(extra_env={"SMOKE_SCREENSHOT": target})
        self.assert_plain_failure(proc, "screenshot")
        self.assertFalse(target.exists())

    def test_success_writes_report_and_screenshot_and_sets_timeouts(self) -> None:
        report = self.tmp / "report.json"
        shot = self.tmp / "shot.png"
        timeout_log = self.tmp / "timeouts.log"
        proc = self.run_smoke(extra_env={
            "SMOKE_REPORT": report,
            "SMOKE_SCREENSHOT": shot,
            "SMOKE_ACTION_TIMEOUT_MS": "1234",
            "FAKE_TIMEOUT_LOG": timeout_log,
        })
        out, err = self.decode(proc)
        self.assertEqual(proc.returncode, 0, out + err)
        self.assertEqual(err, "")
        self.assertEqual(shot.read_bytes(), b"PNG")
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "passed")
        timeouts = timeout_log.read_text(encoding="utf-8")
        self.assertIn("timeout=1234", timeouts)
        self.assertIn("navigation=1234", timeouts)


class HookAdversarialTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="apollyon-hook-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.tmpdir = self.tmp / "tmp"
        self.tmpdir.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.fake_log = self.tmp / "fake.log"
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "FAKE_LOG": str(self.fake_log),
        }

    def binary(self, value) -> bytes:
        return value if isinstance(value, bytes) else os.fsencode(str(value))

    def git(self, cwd: Path, *args, check: bool = True):
        cmd = [b"git"] + [self.binary(arg) for arg in args]
        proc = subprocess.run(cmd, cwd=str(cwd), env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=30)
        if check and proc.returncode != 0:
            self.fail(f"git {' '.join(map(str, args))} failed:\n{proc.stdout!r}\n{proc.stderr!r}")
        return proc

    def init_repo(self, name: str = "repo") -> Path:
        repo = self.tmp / name
        repo.mkdir(parents=True, exist_ok=True)
        self.git(repo, "init", "-q", "-b", "main")
        return repo

    def write(self, path: Path, content: str | bytes) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def fake_script(self, name: str, body: str) -> Path:
        path = self.write(self.bin / name, "#!/usr/bin/env bash\nset -u\n" + body + "\n")
        path.chmod(0o755)
        return path

    def commit(self, repo: Path, message: str = "commit") -> None:
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", message)

    def make_repo_with_remote(self, name: str = "work") -> Path:
        remote = self.tmp / f"{name}.git"
        self.git(self.tmp, "init", "-q", "--bare", str(remote))
        self.git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
        repo = self.init_repo(name)
        self.git(repo, "remote", "add", "origin", str(remote))
        self.write(repo / "base.txt", "base\n")
        self.commit(repo, "base")
        self.git(repo, "push", "-q", "-u", "origin", "main")
        return repo

    def run_hook(self, repo: Path, *args: str, stdin: bytes | None = None,
                 env: dict | None = None, timeout: float = 30):
        run_env = self.env.copy()
        if env:
            run_env.update({key: str(value) for key, value in env.items()})
        return subprocess.run(
            ["bash", str(HOOK), *args],
            cwd=str(repo),
            env=run_env,
            input=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )

    def assert_blocked(self, proc) -> str:
        self.assertEqual(proc.returncode, 1,
                         f"expected block\nstdout={proc.stdout!r}\nstderr={proc.stderr!r}")
        out = proc.stdout.decode("utf-8")
        self.assertIn("PUSH BLOCKED", out)
        return out

    def test_hostile_filenames_are_passed_intact_without_shell_use(self) -> None:
        repo = self.make_repo_with_remote("hostile")
        names = [
            "-rf.py",
            "a b.py",
            "$(touch PWNED).py",
            "semi;colon.py",
            "glob*.py",
            'quote"name.py',
            "back\\slash.py",
            "line\nbreak.py",
        ]
        for name in names:
            self.write(repo / name, "x = 1\n")
        self.commit(repo, "hostile names")
        self.fake_script(
            "ruff",
            'for a in "$@"; do printf "%s" "$a"; printf "\\0"; done >> "$FAKE_LOG"\n'
            'echo "ruff complaint"\n'
            'exit 1',
        )
        proc = self.run_hook(repo, "--check")
        self.assert_blocked(proc)
        self.assertNotIn("Traceback", proc.stdout.decode("utf-8") + proc.stderr.decode("utf-8"))
        self.assertFalse((repo / "PWNED").exists(), "a file name was executed as a command")
        raw = self.fake_log.read_bytes()
        args = raw.split(b"\0")
        if args and args[-1] == b"":
            args.pop()
        got = [self.binary(item).decode("utf-8") for item in args]
        expected = ["check"] + ["./" + name for name in names]
        self.assertEqual(sorted(got), sorted(expected))

    def test_very_large_test_output_is_bounded_and_plain(self) -> None:
        repo = self.init_repo("large")
        self.write(repo / "Makefile", "test:\n\t@true\n")
        self.commit(repo, "makefile")
        self.fake_script(
            "make",
            'python3 - <<\'PY\'\n'
            'import sys\n'
            'for i in range(5000):\n'
            '    print(f"FAILED tests/test_{i}.py::test_case - AssertionError")\n'
            'sys.stdout.write("A" * 2000000 + "\\n")\n'
            'sys.exit(1)\n'
            'PY',
        )
        start = time.monotonic()
        proc = self.run_hook(repo, "--check", timeout=20)
        elapsed = time.monotonic() - start
        out = self.assert_blocked(proc)
        self.assertLess(len(proc.stdout), 64 * 1024, f"hook printed {len(proc.stdout)} bytes")
        self.assertIn("FAILED tests/test_", out)
        self.assertLess(elapsed, 15)

    def test_very_large_single_line_output_is_bounded(self) -> None:
        repo = self.init_repo("large-line")
        self.write(repo / "Makefile", "test:\n\t@true\n")
        self.commit(repo, "makefile")
        self.fake_script(
            "make",
            'python3 - <<\'PY\'\n'
            'import sys\n'
            'sys.stdout.write("B" * 2000000 + "\\n")\n'
            'sys.exit(1)\n'
            'PY',
        )
        proc = self.run_hook(repo, "--check", timeout=20)
        out = self.assert_blocked(proc)
        self.assertLess(len(proc.stdout), 64 * 1024, f"hook printed {len(proc.stdout)} bytes")
        self.assertIn("[output truncated after 1048576 bytes]", out)
        self.assertIn("tests", out)

    def test_non_utf8_step_output_is_plain_and_valid_log(self) -> None:
        repo = self.init_repo("nonutf8")
        self.write(repo / "Makefile", "test:\n\t@true\n")
        self.commit(repo, "makefile")
        self.fake_script(
            "make",
            "printf 'FAIL: tests/test_bad.py - \\377\\376\\200 bad bytes\\n'\n"
            "printf 'AssertionError: \\377oops\\n'\n"
            "exit 1",
        )
        proc = self.run_hook(repo, "--check")
        out = self.assert_blocked(proc)
        self.assertNotIn("Traceback", out)
        self.assertIn("FAIL: tests/test_bad.py", out)
        self.assertNotIn("\ufffd", out)
        raw_file = proc.stdout + proc.stderr
        raw_file.decode("utf-8")
        log = (repo / ".git" / "pre-push-audit.log").read_bytes()
        log.decode("utf-8")
        entries = [json.loads(line) for line in log.decode("utf-8").splitlines() if line]
        self.assertEqual(entries[-1]["result"], "blocked")

    def test_non_utf8_bytes_in_ref_are_plain_and_log_is_valid(self) -> None:
        repo = self.init_repo("badref")
        self.write(repo / "a.txt", "base\n")
        self.commit(repo, "base")
        sha = self.git(repo, "rev-parse", "HEAD").stdout.strip().decode("ascii")
        stdin = b"refs/heads/bad\xffname " + sha.encode() + b" refs/heads/main " + b"f" * 40 + b"\n"
        proc = self.run_hook(
            repo,
            stdin=stdin,
            env={
                "PRE_PUSH_AUDIT_SKIP_CONFLICTS": "1",
                "PRE_PUSH_AUDIT_SKIP_CLEAN": "1",
                "PRE_PUSH_AUDIT_SKIP_LINT": "1",
                "PRE_PUSH_AUDIT_SKIP_TESTS": "1",
                "PRE_PUSH_AUDIT_SKIP_GODOT": "1",
            },
        )
        self.assert_blocked(proc)
        proc.stdout.decode("utf-8")
        proc.stderr.decode("utf-8")
        log = (repo / ".git" / "pre-push-audit.log").read_bytes()
        text = log.decode("utf-8")
        entries = [json.loads(line) for line in text.splitlines() if line]
        self.assertEqual(entries[-1]["result"], "blocked")
        self.assertTrue(any("divergence" in item for item in entries[-1]["fails"]))

    def test_test_step_exiting_zero_after_printing_error_blocks(self) -> None:
        repo = self.init_repo("zero-test")
        self.write(repo / "Makefile", "test:\n\t@true\n")
        self.commit(repo, "makefile")
        self.fake_script("make", "echo 'ERROR: suite failed but exit is zero'\nexit 0")
        proc = self.run_hook(repo, "--check")
        out = self.assert_blocked(proc)
        self.assertIn("exited 0 but printed an error", out)
        self.assertIn("ERROR: suite failed but exit is zero", out)

    def test_passing_test_suite_with_expected_error_line_is_allowed(self) -> None:
        repo = self.init_repo("expected-error")
        self.write(
            repo / "tests" / "test_sample.py",
            "import sys\n"
            "import unittest\n"
            "class SampleTest(unittest.TestCase):\n"
            "    def test_expected_error_text(self):\n"
            "        print('error: expected refusal path', file=sys.stderr)\n"
            "        self.assertTrue(True)\n",
        )
        self.commit(repo, "passing test with error line")
        proc = self.run_hook(repo, "--check")
        out = proc.stdout.decode("utf-8")
        self.assertEqual(proc.returncode, 0, out + proc.stderr.decode("utf-8"))
        self.assertIn("PUSH ALLOWED", out)
        self.assertIn("unittest passed", out)

    def test_lint_step_exiting_zero_after_printing_error_blocks(self) -> None:
        repo = self.make_repo_with_remote("zero-lint")
        self.write(repo / "app.py", "x = 1\n")
        self.commit(repo, "python")
        self.fake_script("ruff", "echo 'error: lint failed but exit is zero'\nexit 0")
        proc = self.run_hook(repo, "--check")
        out = self.assert_blocked(proc)
        self.assertIn("ruff exited 0 but printed an error", out)
        self.assertIn("error: lint failed but exit is zero", out)


class RepositoryGuardTest(unittest.TestCase):
    def ci_text(self) -> str:
        return CI.read_text(encoding="utf-8")

    def job_block(self, name: str) -> str:
        text = self.ci_text()
        match = re.search(
            rf"(?ms)^  {re.escape(name)}:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)",
            text,
        )
        self.assertIsNotNone(match, f"missing CI job {name}")
        return match.group(1)

    def test_timeline_smoke_pins_image_and_playwright_version(self) -> None:
        block = self.job_block("timeline-smoke")
        self.assertIn("    runs-on: ubuntu-24.04\n", block)
        self.assertNotRegex(block, r"(?m)^\s*runs-on:\s*ubuntu-latest\s*$")
        self.assertIn("python-version: '3.12'", block)
        self.assertIn("python -m pip install playwright==1.56.0", block)
        self.assertIn("python -m playwright install --with-deps chromium", block)
        self.assertIn("timeout-minutes: 10", block)
        doc = AUDIT_DOC.read_text(encoding="utf-8")
        self.assertIn("ubuntu-24.04", doc)
        self.assertIn("playwright==1.56.0", doc)
        self.assertIn("Chromium 141.0.7390.37", doc)

    def test_ci_guards_error_text_and_artifact_paths(self) -> None:
        block = self.job_block("timeline-smoke")
        self.assertIn("SMOKE_REPORT: smoke-artifacts/smoke-report.json", block)
        self.assertIn("SMOKE_SCREENSHOT: smoke-artifacts/smoke.png", block)
        self.assertIn("grep -qE '^error:' smoke-artifacts/smoke.log", block)
        self.assertIn("if-no-files-found: error", block)
        self.assertIn("smoke-artifacts directory is read-only", block)

    def test_smoke_module_defaults_are_bounded(self) -> None:
        spec = importlib.util.spec_from_file_location("apollyon_smoke_guard", SMOKE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertGreater(module.DEFAULT_ACTION_TIMEOUT_MS, 0)
        self.assertLessEqual(module.DEFAULT_ACTION_TIMEOUT_MS, 60000)
        self.assertGreater(module.DEFAULT_TEST_TIMEOUT_SECONDS, 0)
        self.assertLessEqual(module.DEFAULT_TEST_TIMEOUT_SECONDS, 300)


if __name__ == "__main__":
    unittest.main()
