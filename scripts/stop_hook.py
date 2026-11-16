"""Claude Code *Stop* hook: enforce the production-to-test ratio on stop.

This is the Claude-Code-specific glue around the reusable :mod:`test_ratio`
module. It reads the hook payload on stdin, manages a bounded retry counter so
the hook can never loop forever, and maps the ratio result to the hook exit
contract:

- exit ``0``  allow the stop (ratio passes, or the retry limit released it);
- exit ``2``  block the stop and feed the message back on stderr.

Exit code ``1`` is never used for a failed check, because Claude Code treats ``1``
as a non-blocking error.

The retry counter lives outside tracked files (under ``.git/`` by default), so it
is never committed and resets on every pass and on release.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path

import test_ratio

DEFAULT_RETRY_LIMIT = 3


def _project_dir() -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if out:
            return Path(out)
    except subprocess.CalledProcessError:
        pass
    return Path.cwd()


def _git_dir(project_dir: Path) -> Path:
    """Resolve the real git directory for the retry counter.

    In a linked worktree ``<root>/.git`` is a *file* (a gitdir pointer), not a
    directory, so we ask git for the absolute git dir (a real, writable directory
    per worktree). Falls back to ``<root>/.git`` when git is unavailable.
    """
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--absolute-git-dir"],
            cwd=project_dir,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if out:
            return Path(out)
    except (OSError, subprocess.CalledProcessError):
        pass
    return project_dir / ".git"


def _retry_file(project_dir: Path) -> Path:
    override = os.environ.get("TEST_RATIO_RETRY_FILE")
    if override:
        return Path(override)
    return _git_dir(project_dir) / ".pdf_extract_stop_hook_retries"


def _retry_limit() -> int:
    raw = os.environ.get("TEST_RATIO_RETRY_LIMIT")
    if raw and raw.isdigit():
        return int(raw)
    return DEFAULT_RETRY_LIMIT


def _read_counter(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def _write_counter(path: Path, value: int) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(value), encoding="utf-8")
    except OSError:
        pass  # a missing counter only means the loop guard restarts; never fatal


def _clear_counter(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()


def run(payload: dict[str, object], project_dir: Path) -> int:
    """Core hook logic; returns the process exit code."""
    stop_hook_active = bool(payload.get("stop_hook_active"))
    retry_file = _retry_file(project_dir)
    limit = _retry_limit()

    config = test_ratio.load_config(None, project_dir)
    result = test_ratio.check(project_dir, config)

    if result.passed:
        _clear_counter(retry_file)
        return 0

    # Failing: count this block. A fresh stop (hook not already active) starts a
    # new cycle at zero so stale counts never leak between cycles.
    count = (_read_counter(retry_file) if stop_hook_active else 0) + 1
    if count > limit:
        _clear_counter(retry_file)
        print(
            f"WARNING: test-ratio still failing after {limit} retries; releasing the stop. "
            f"{result.message()}",
        )
        return 0

    _write_counter(retry_file, count)
    print(result.message(), file=sys.stderr)
    return 2


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    return run(payload, _project_dir())


if __name__ == "__main__":
    raise SystemExit(main())
