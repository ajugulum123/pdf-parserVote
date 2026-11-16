"""Tests for the Claude Code Stop-hook wrapper."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import stop_hook


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "README.md").write_text("# base\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        "[tool.test_ratio]\nforce_prod_globs = []\n", encoding="utf-8"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    _git(repo, "checkout", "-b", "feature")
    return repo


@pytest.fixture
def retry_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "retries"
    monkeypatch.setenv("TEST_RATIO_RETRY_FILE", str(path))
    monkeypatch.setenv("TEST_RATIO_RETRY_LIMIT", "3")
    return path


def _add_untested_prod(repo: Path, lines: int = 40) -> None:
    src = repo / "packages" / "core" / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "a.py").write_text("\n".join(f"x = {i}" for i in range(lines)) + "\n", encoding="utf-8")


def test_pass_allows_stop_and_clears_counter(repo: Path, retry_file: Path) -> None:
    retry_file.write_text("2", encoding="utf-8")  # stale count from a prior cycle
    code = stop_hook.run({"stop_hook_active": True}, repo)
    assert code == 0
    assert not retry_file.exists()


def test_failure_blocks_with_exit_2(
    repo: Path, retry_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_untested_prod(repo)
    code = stop_hook.run({"stop_hook_active": False}, repo)
    assert code == 2
    assert retry_file.read_text(encoding="utf-8") == "1"
    assert "FAIL" in capsys.readouterr().err


def test_retry_counter_increments_then_releases(
    repo: Path, retry_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_untested_prod(repo)
    # First (fresh) stop resets to 0 then blocks at 1.
    assert stop_hook.run({"stop_hook_active": False}, repo) == 2
    assert retry_file.read_text(encoding="utf-8") == "1"
    capsys.readouterr()
    # Subsequent active retries climb to the limit, still blocking.
    assert stop_hook.run({"stop_hook_active": True}, repo) == 2
    assert retry_file.read_text(encoding="utf-8") == "2"
    capsys.readouterr()
    assert stop_hook.run({"stop_hook_active": True}, repo) == 2
    assert retry_file.read_text(encoding="utf-8") == "3"
    capsys.readouterr()
    # Exceeding the limit releases the stop with a user-facing warning and clears.
    assert stop_hook.run({"stop_hook_active": True}, repo) == 0
    out = capsys.readouterr().out
    assert "WARNING" in out
    assert "releasing the stop" in out
    assert not retry_file.exists()


def test_fresh_stop_ignores_stale_counter(repo: Path, retry_file: Path) -> None:
    _add_untested_prod(repo)
    retry_file.write_text("99", encoding="utf-8")
    # stop_hook_active False -> fresh cycle, counter restarts at 1 (blocks, not releases).
    assert stop_hook.run({"stop_hook_active": False}, repo) == 2
    assert retry_file.read_text(encoding="utf-8") == "1"


def test_retry_limit_default_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_RATIO_RETRY_LIMIT", raising=False)
    assert stop_hook._retry_limit() == stop_hook.DEFAULT_RETRY_LIMIT
    monkeypatch.setenv("TEST_RATIO_RETRY_LIMIT", "7")
    assert stop_hook._retry_limit() == 7
    monkeypatch.setenv("TEST_RATIO_RETRY_LIMIT", "not-a-number")
    assert stop_hook._retry_limit() == stop_hook.DEFAULT_RETRY_LIMIT


def test_retry_file_default_and_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_RATIO_RETRY_FILE", raising=False)
    # No git repo here -> falls back to <root>/.git.
    assert stop_hook._retry_file(tmp_path) == tmp_path / ".git" / ".pdf_extract_stop_hook_retries"
    override = tmp_path / "custom"
    monkeypatch.setenv("TEST_RATIO_RETRY_FILE", str(override))
    assert stop_hook._retry_file(tmp_path) == override


def test_retry_file_resolves_git_dir_in_repo(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_RATIO_RETRY_FILE", raising=False)
    path = stop_hook._retry_file(repo)
    # Must live under a real, writable git directory (not a worktree .git pointer file).
    assert path.name == ".pdf_extract_stop_hook_retries"
    assert path.parent.is_dir()
    path.write_text("1", encoding="utf-8")
    assert path.read_text(encoding="utf-8") == "1"


def test_project_dir_prefers_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    assert stop_hook._project_dir() == tmp_path


def test_main_handles_malformed_stdin(
    repo: Path, retry_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo))
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    # No prod changes in this clean repo -> passes -> exit 0, even with bad stdin.
    assert stop_hook.main() == 0
