"""Tests for the production-to-test ratio checker."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import test_ratio
from test_ratio import Category, RatioConfig, classify, evaluate

CONFIG = RatioConfig(force_prod_globs=("scripts/test_ratio.py",))


# --------------------------------------------------------------------------- #
# classify (pure)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("packages/core/src/pdf_extract_core/triage.py", Category.PROD),
        ("scripts/run_thing.py", Category.PROD),  # scripts count as production
        ("evals/run.py", Category.PROD),  # evals count as production
        ("packages/core/tests/test_triage.py", Category.TEST),
        ("scripts/tests/test_ratio_check.py", Category.TEST),
        ("packages/core/foo_test.py", Category.TEST),
        ("integrations/mastra/src/flow.spec.ts", Category.TEST),
        ("integrations/mastra/src/flow.test.ts", Category.TEST),
        ("README.md", Category.EXEMPT),
        ("pyproject.toml", Category.EXEMPT),
        (".github/workflows/ci.yml", Category.EXEMPT),
        (".gitignore", Category.EXEMPT),
        ("packages/storage-gcp/migrations/001_init.sql", Category.EXEMPT),
        ("deploy/gcp/main.tf", Category.EXEMPT),
        # The ratio module is named like a test but is production via force_prod.
        ("scripts/test_ratio.py", Category.PROD),
    ],
)
def test_classify(path: str, expected: Category) -> None:
    assert classify(path, CONFIG) is expected


# --------------------------------------------------------------------------- #
# evaluate (pure)
# --------------------------------------------------------------------------- #
def test_evaluate_passes_within_ratio() -> None:
    result = evaluate(
        {"packages/core/src/a.py": 100, "packages/core/tests/test_a.py": 60},
        CONFIG,
    )
    assert result.passed
    assert result.prod_lines == 100
    assert result.test_lines == 60


def test_evaluate_fails_when_prod_outgrows_tests() -> None:
    result = evaluate(
        {"packages/core/src/a.py": 100, "packages/core/tests/test_a.py": 10},
        CONFIG,
    )
    assert not result.passed
    assert result.prod_paths == ("packages/core/src/a.py",)
    assert "FAIL" in result.message()
    assert "10.00:1" in result.message()  # 100 / 10 vs target 2:1


def test_evaluate_passes_at_exact_boundary() -> None:
    # prod == target * test is the inclusive boundary.
    result = evaluate({"src/a.py": 100, "tests/test_a.py": 50}, CONFIG)
    assert result.passed


def test_evaluate_empty_diff_passes() -> None:
    result = evaluate({}, CONFIG)
    assert result.passed
    assert "no countable production changes" in result.message()


def test_evaluate_only_exempt_changes_pass() -> None:
    result = evaluate({"README.md": 500, "pyproject.toml": 30}, CONFIG)
    assert result.passed
    assert result.prod_lines == 0


def test_evaluate_only_tests_pass() -> None:
    result = evaluate({"packages/core/tests/test_a.py": 80}, CONFIG)
    assert result.passed
    assert result.test_lines == 80


def test_evaluate_prod_with_zero_tests_fails() -> None:
    result = evaluate({"packages/core/src/a.py": 1}, CONFIG)
    assert not result.passed
    assert result.observed_ratio is None
    assert "inf:1" in result.message()


def test_evaluate_refactor_exempt_passes() -> None:
    result = evaluate({"packages/core/src/a.py": 999}, CONFIG, exempted=True)
    assert result.passed
    assert "refactor" in result.message()


# --------------------------------------------------------------------------- #
# config loading
# --------------------------------------------------------------------------- #
def test_load_config_from_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.test_ratio]\n"
        "target_ratio = 3.0\n"
        'base_branch = "develop"\n'
        'force_prod_globs = ["scripts/test_ratio.py"]\n',
        encoding="utf-8",
    )
    config = test_ratio.load_config(None, tmp_path)
    assert config.target_ratio == 3.0
    assert config.base_branch == "develop"
    assert config.force_prod_globs == ("scripts/test_ratio.py",)


def test_load_config_missing_file_uses_defaults(tmp_path: Path) -> None:
    config = test_ratio.load_config(None, tmp_path)
    assert config == RatioConfig()


# --------------------------------------------------------------------------- #
# numstat parsing
# --------------------------------------------------------------------------- #
def test_parse_numstat_handles_renames() -> None:
    assert test_ratio._parse_numstat_path("a/old.py") == "a/old.py"
    assert test_ratio._parse_numstat_path("a/{old => new}/x.py") == "a/new/x.py"
    assert test_ratio._parse_numstat_path("old.py => new.py") == "new.py"


def test_added_from_numstat_skips_binary() -> None:
    output = "10\t2\tsrc/a.py\n-\t-\tassets/logo.png\n"
    added = test_ratio._added_from_numstat(output)
    assert added == {"src/a.py": 10}


# --------------------------------------------------------------------------- #
# integration: real temporary git repository
# --------------------------------------------------------------------------- #
def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "README.md").write_text("# base\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    _git(repo, "checkout", "-b", "feature")
    return repo


def test_check_fails_on_untested_prod(git_repo: Path) -> None:
    src = git_repo / "packages" / "core" / "src"
    src.mkdir(parents=True)
    (src / "a.py").write_text("\n".join(f"x = {i}" for i in range(40)) + "\n", encoding="utf-8")
    result = test_ratio.check(git_repo, RatioConfig())
    assert not result.passed
    assert "packages/core/src/a.py" in result.prod_paths


def test_check_passes_with_tests(git_repo: Path) -> None:
    src = git_repo / "packages" / "core" / "src"
    tests = git_repo / "packages" / "core" / "tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)
    (src / "a.py").write_text("\n".join(f"x = {i}" for i in range(20)) + "\n", encoding="utf-8")
    (tests / "test_a.py").write_text(
        "\n".join(f"assert {i} == {i}" for i in range(20)) + "\n", encoding="utf-8"
    )
    result = test_ratio.check(git_repo, RatioConfig())
    assert result.passed


def test_check_counts_committed_and_untracked(git_repo: Path) -> None:
    src = git_repo / "src"
    src.mkdir()
    (src / "committed.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
    _git(git_repo, "add", ".")
    _git(git_repo, "commit", "-m", "add committed")
    (src / "untracked.py").write_text("c = 3\n", encoding="utf-8")
    added = test_ratio.collect_added_lines(git_repo, "main")
    assert added["src/committed.py"] == 2
    assert added["src/untracked.py"] == 1


def test_is_refactor_requires_all_commits_tagged(git_repo: Path) -> None:
    (git_repo / "x.py").write_text("a = 1\n", encoding="utf-8")
    _git(git_repo, "add", ".")
    _git(git_repo, "commit", "-m", "[refactor] move things")
    assert test_ratio.is_refactor(git_repo, RatioConfig(), flag=False)
    (git_repo / "y.py").write_text("b = 2\n", encoding="utf-8")
    _git(git_repo, "add", ".")
    _git(git_repo, "commit", "-m", "add a feature")
    # One untagged commit among tagged ones must not exempt.
    assert not test_ratio.is_refactor(git_repo, RatioConfig(), flag=False)


def test_check_refactor_flag_exempts(git_repo: Path) -> None:
    src = git_repo / "src"
    src.mkdir()
    (src / "a.py").write_text("\n".join(f"x = {i}" for i in range(50)) + "\n", encoding="utf-8")
    result = test_ratio.check(git_repo, RatioConfig(), refactor_flag=True)
    assert result.passed
    assert result.exempted


# --------------------------------------------------------------------------- #
# CLI (main)
# --------------------------------------------------------------------------- #
def test_main_returns_0_on_clean_repo(git_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = test_ratio.main(["--repo", str(git_repo), "--base", "main"])
    assert code == 0
    assert "no countable production changes" in capsys.readouterr().out


def test_main_returns_2_on_untested_prod(
    git_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = git_repo / "packages" / "core" / "src"
    src.mkdir(parents=True)
    (src / "a.py").write_text("\n".join(f"x = {i}" for i in range(40)) + "\n", encoding="utf-8")
    code = test_ratio.main(["--repo", str(git_repo), "--base", "main"])
    assert code == 2
    assert "FAIL" in capsys.readouterr().err


def test_main_refactor_flag_returns_0(git_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = git_repo / "packages" / "core" / "src"
    src.mkdir(parents=True)
    (src / "a.py").write_text("\n".join(f"x = {i}" for i in range(40)) + "\n", encoding="utf-8")
    code = test_ratio.main(["--repo", str(git_repo), "--base", "main", "--refactor"])
    assert code == 0


def test_main_target_override_quiet(git_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # A generous target plus --quiet: passes with no stdout.
    src = git_repo / "packages" / "core" / "src"
    tests = git_repo / "packages" / "core" / "tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)
    (src / "a.py").write_text("\n".join(f"x = {i}" for i in range(40)) + "\n", encoding="utf-8")
    (tests / "test_a.py").write_text("assert True\n", encoding="utf-8")
    code = test_ratio.main(
        ["--repo", str(git_repo), "--base", "main", "--target", "100", "--quiet"]
    )
    assert code == 0
    assert capsys.readouterr().out == ""
