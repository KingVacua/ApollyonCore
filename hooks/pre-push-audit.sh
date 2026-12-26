#!/usr/bin/env bash
#
# ─────────────────────────────────────────────────────────────────────────────
#  VacuaInterval · Pre-Push Audit Gate  v1.1.0
#
#  A Git pre-push hook that refuses to let a push through until the repository
#  passes a six-point audit:
#
#    [1] merge conflicts  — no unmerged paths, no leftover conflict markers,
#                           no merge/cherry-pick/revert in progress, and a
#                           trial merge against the remote detects conflicts
#                           before they happen
#    [2] working tree     — nothing staged or unstaged (untracked = warning)
#    [3] divergence       — branch is not behind the remote
#    [4] linters          — npm lint / eslint / prettier / ruff / flake8 /
#                           golangci-lint / go vet / shellcheck on pushed files
#    [5] tests            — npm test / make test / pytest / unittest / go test / cargo test
#    [6] headless checks  — the Godot play-through and play-guide drift checks,
#                           when both game check scripts exist and a Godot
#                           binary is on PATH or in GODOT_BIN; skipped otherwise
#
#  Usage (automatic):  installed as .git/hooks/pre-push by install.sh
#  Usage (manual):     hooks/pre-push-audit.sh --check
#  Break-glass:        git push --no-verify
#  Config:            .pre-push-audit.conf (sourced when untracked and not
#                     world-writable; see .pre-push-audit.conf.example)
#  Audit log:         $(git rev-parse --git-dir)/pre-push-audit.log (one JSON
#                     line per attempt)
#
#  Requires bash 3.2+ (macOS default compatible). No network access needed
#  beyond what the underlying test/lint commands themselves use.
# ────────────────────────────────────────────────────────────────────────────

set -uo pipefail

VERSION="1.1.0"

# ── Configuration defaults (override via .pre-push-audit.conf) ───────────────
BLOCK_CONFLICTS=1     # block push on unmerged paths / conflict markers
BLOCK_UNCOMMITTED=1   # block push on staged or unstaged changes
WARN_UNTRACKED=1      # warn (don't block) on untracked files
BLOCK_BEHIND=1        # block push when local branch is behind remote
BLOCK_LINT=1          # block push when linters fail
BLOCK_TESTS=1         # block push when the test suite fails
BLOCK_GODOT=1         # block push when an available Godot headless check fails
TEST_TIMEOUT=600      # test suite timeout, seconds
LINT_TIMEOUT=300      # per-linter timeout, seconds
GODOT_TIMEOUT=420     # headless play-through check timeout, seconds
MAX_STEP_OUTPUT_BYTES=1048576  # captured output per step, bytes
LOG_ENABLED=1
# --git-dir, not ".git": in a worktree .git is a file, not a directory.
LOG_FILE="$(git rev-parse --git-dir 2>/dev/null || echo .git)/pre-push-audit.log"

# The config is shell, so only read a copy that git does not track and that
# no one else can write. A tracked config would let any branch run commands
# on the pusher's machine.
CONF_FILE=".pre-push-audit.conf"
if [ -f "$CONF_FILE" ]; then
  if git ls-files --error-unmatch "$CONF_FILE" >/dev/null 2>&1; then
    echo "pre-push-audit: ignoring $CONF_FILE — it is tracked by git; keep local config untracked" >&2
  elif [ -n "$(find "$CONF_FILE" -maxdepth 0 -perm -o+w 2>/dev/null)" ]; then
    echo "pre-push-audit: ignoring $CONF_FILE — it is world-writable" >&2
  else
    # shellcheck disable=SC1090,SC1091
    . "./$CONF_FILE"
  fi
fi

# ── Break-glass environment switches (in addition to git push --no-verify) ───
if [ "${PRE_PUSH_AUDIT_SKIP:-0}" = "1" ]; then
  BLOCK_CONFLICTS=0; BLOCK_UNCOMMITTED=0; BLOCK_BEHIND=0; BLOCK_LINT=0; BLOCK_TESTS=0; BLOCK_GODOT=0
fi
[ "${PRE_PUSH_AUDIT_SKIP_CONFLICTS:-0}" = "1" ] && BLOCK_CONFLICTS=0
[ "${PRE_PUSH_AUDIT_SKIP_CLEAN:-0}"    = "1" ] && BLOCK_UNCOMMITTED=0
[ "${PRE_PUSH_AUDIT_SKIP_BEHIND:-0}"  = "1" ] && BLOCK_BEHIND=0
[ "${PRE_PUSH_AUDIT_SKIP_LINT:-0}"    = "1" ] && BLOCK_LINT=0
[ "${PRE_PUSH_AUDIT_SKIP_TESTS:-0}"   = "1" ] && BLOCK_TESTS=0
[ "${PRE_PUSH_AUDIT_SKIP_GODOT:-0}"   = "1" ] && BLOCK_GODOT=0

# ── Terminal colors (disabled when not a TTY) ────────────────────────────────
if [ -t 1 ]; then
  R=$'\033[0m'; B=$'\033[1m'; DIM=$'\033[2m'
  RED=$'\033[31m'; GRN=$'\033[32m'; YLW=$'\033[33m'; BLU=$'\033[34m'
else
  R=""; B=""; DIM=""; RED=""; GRN=""; YLW=""; BLU=""
fi

TIMEOUT_BIN="$(command -v timeout || command -v gtimeout || true)"

# Replace non-ASCII/non-printable bytes in captured output, and cap line length.
plain_output() {
  LC_ALL=C tr -c '\012\040-\176' '?' \
    | LC_ALL=C awk '{ if (length($0) > 240) $0 = substr($0, 1, 237) "..."; print }'
}

safe_inline() {  # safe_inline <text>
  printf '%s' "$1" | LC_ALL=C tr -c '\040-\176' '?' \
    | LC_ALL=C awk '{ if (length($0) > 240) $0 = substr($0, 1, 237) "..."; printf "%s", $0 }'
}

display_content() {  # valid UTF-8 for a summary row; controls become ?
  if command -v iconv >/dev/null 2>&1; then
    printf '%s' "$1" | iconv -f UTF-8 -t UTF-8 -c 2>/dev/null \
      | LC_ALL=C tr '\000-\010\013\014\016-\037\177' '?'
  else
    safe_inline "$1"
  fi
}

# ── Output helpers ──────────────────────────────────────────────────────────
say()  { printf '%s\n' "$*"; }
hdr()  { say ""; say "${B}${BLU}── $* ──${R}"; }
bad()  { say "  ${RED}✗${R} $*"; }
warn() { say "  ${YLW}!${R} $*"; }
note() { say "  ${DIM}$*${R}"; }

# ── Result collection ─────────────────────────────────────────────────────────
declare -a ROW_LABELS=() ROW_STATUS=() RTOW_DETAIL...