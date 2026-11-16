"""Production-to-test line-ratio checker.

A self-contained, dependency-free (stdlib-only) and config-driven checker that
counts *added* lines in the current diff, splits them into production and test
code, and verifies that production code does not outgrow test code beyond a
configurable ratio.

Design goals:
- Reusable and portable: no project-specific values are hardcoded here; every
  path class and the target ratio come from configuration (a TOML file and/or
  CLI overrides), so the module can be dropped into any repository.
- Deterministic and testable: the pure functions (`classify`, `evaluate`) take
  plain data so they can be unit-tested without a git repository, while the git
  plumbing is isolated in small functions.

Exit codes (see :func:`main`):
- ``0``  ratio passes, or nothing countable changed.
- ``2``  ratio fails; a message naming the ratio and the untested production
         files is written to stderr.
"""

from __future__ import annotations

import argparse
import fnmatch
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path, PurePosixPath

# The empty-tree object hash; used as a safe fallback base when no real base
# commit can be resolved (e.g. a brand-new repository with no history).
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class Category(StrEnum):
    """Classification of a changed path."""

    EXEMPT = "exempt"
    TEST = "test"
    PROD = "prod"


@dataclass(frozen=True)
class RatioConfig:
    """Configuration for the ratio check.

    All values are overridable via a TOML ``[tool.test_ratio]`` table or CLI
    flags, so no repository-specific knowledge lives in the code.
    """

    target_ratio: float = 2.0
    base_branch: str = "main"
    refactor_tag: str = "[refactor]"
    exempt_globs: tuple[str, ...] = (
        "*.md",
        "*.toml",
        "*.yaml",
        "*.yml",
        "*.cfg",
        "*.ini",
        "*.json",
        "*.lock",
        "*.tf",
        ".python-version",
        ".gitignore",
        "*/migrations/*",
        "migrations/*",
    )
    test_dir_names: tuple[str, ...] = ("tests",)
    test_file_globs: tuple[str, ...] = (
        "test_*.py",
        "*_test.py",
        "*.test.ts",
        "*.spec.ts",
    )
    # Paths that must count as production even when their basename looks like a
    # test file (e.g. this very module, ``scripts/test_ratio.py``). Project
    # config supplies these; the default is empty so the module stays generic.
    force_prod_globs: tuple[str, ...] = ()

    @staticmethod
    def from_mapping(data: Mapping[str, object]) -> RatioConfig:
        """Build a config from a parsed TOML mapping, ignoring unknown keys."""
        defaults = RatioConfig()
        return RatioConfig(
            target_ratio=_as_float(data.get("target_ratio"), defaults.target_ratio),
            base_branch=_as_str(data.get("base_branch"), defaults.base_branch),
            refactor_tag=_as_str(data.get("refactor_tag"), defaults.refactor_tag),
            exempt_globs=_as_str_tuple(data.get("exempt_globs"), defaults.exempt_globs),
            test_dir_names=_as_str_tuple(data.get("test_dir_names"), defaults.test_dir_names),
            test_file_globs=_as_str_tuple(data.get("test_file_globs"), defaults.test_file_globs),
            force_prod_globs=_as_str_tuple(data.get("force_prod_globs"), defaults.force_prod_globs),
        )


@dataclass(frozen=True)
class RatioResult:
    """Outcome of evaluating a set of added-line counts."""

    prod_lines: int
    test_lines: int
    target_ratio: float
    prod_paths: tuple[str, ...]
    exempted: bool = False

    @property
    def passed(self) -> bool:
        # Passes when nothing countable changed, or production code stays within
        # ``target_ratio`` times the test code.
        if self.exempted or self.prod_lines == 0:
            return True
        return self.prod_lines <= self.target_ratio * self.test_lines

    @property
    def observed_ratio(self) -> float | None:
        if self.test_lines == 0:
            return None
        return self.prod_lines / self.test_lines

    def message(self) -> str:
        """Human-readable summary for hook/CI output."""
        if self.exempted:
            return "test-ratio: diff marked as a pure refactor; skipped."
        if self.prod_lines == 0:
            return "test-ratio: no countable production changes; OK."
        ratio_txt = f"{self.observed_ratio:.2f}:1" if self.observed_ratio is not None else "inf:1"
        target_txt = f"{self.target_ratio:.2f}:1"
        head = (
            f"test-ratio: {self.prod_lines} production vs {self.test_lines} test added lines "
            f"= {ratio_txt} (target {target_txt} or better)."
        )
        if self.passed:
            return f"{head} OK."
        files = "\n".join(f"  - {p}" for p in self.prod_paths)
        return (
            f"{head} FAIL.\n"
            f"Production files changed without enough accompanying tests:\n{files}\n"
            f"Add tests, raise coverage, or mark a pure refactor with --refactor "
            f"(or a {self.target_ratio!r} ratio override)."
        )


# --------------------------------------------------------------------------- #
# Classification (pure)
# --------------------------------------------------------------------------- #
def classify(path: str, config: RatioConfig) -> Category:
    """Classify a repo-relative path as exempt, test, or production.

    Precedence: exempt -> forced-production -> test -> production.
    """
    posix = PurePosixPath(path)
    full = posix.as_posix()
    if _matches_any(full, config.exempt_globs):
        return Category.EXEMPT
    if _matches_any(full, config.force_prod_globs):
        return Category.PROD
    if any(part in config.test_dir_names for part in posix.parts):
        return Category.TEST
    if _matches_any(posix.name, config.test_file_globs):
        return Category.TEST
    return Category.PROD


def evaluate(
    added_by_path: Mapping[str, int], config: RatioConfig, *, exempted: bool = False
) -> RatioResult:
    """Reduce a map of path -> added-line count into a :class:`RatioResult`."""
    prod_lines = 0
    test_lines = 0
    prod_paths: list[str] = []
    for path, added in added_by_path.items():
        category = classify(path, config)
        if category is Category.PROD:
            prod_lines += added
            if added > 0:
                prod_paths.append(path)
        elif category is Category.TEST:
            test_lines += added
    return RatioResult(
        prod_lines=prod_lines,
        test_lines=test_lines,
        target_ratio=config.target_ratio,
        prod_paths=tuple(sorted(prod_paths)),
        exempted=exempted,
    )


# --------------------------------------------------------------------------- #
# Git plumbing
# --------------------------------------------------------------------------- #
def _run_git(repo: Path, args: Sequence[str]) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def _resolve_base(repo: Path, base_branch: str) -> str:
    """Resolve the commit to diff against: merge-base with the base branch.

    Falls back to the base ref itself, then to the empty tree, so the checker
    never crashes on a fresh branch or a repo without the base branch.
    """
    for candidate in (("merge-base", base_branch, "HEAD"), ("rev-parse", "--verify", base_branch)):
        try:
            out = _run_git(repo, candidate).strip()
        except subprocess.CalledProcessError:
            continue
        if out:
            return out
    return _EMPTY_TREE


def _parse_numstat_path(raw: str) -> str:
    """Extract the (new) path from a numstat path field, handling renames.

    Git renders renames as ``old => new`` or ``dir/{old => new}/file``; we take
    the resulting path so the changed file is attributed correctly.
    """
    if "=>" not in raw:
        return raw.strip()
    if "{" in raw and "}" in raw:
        prefix, rest = raw.split("{", 1)
        inner, suffix = rest.split("}", 1)
        _, new = inner.split("=>", 1)
        return f"{prefix}{new.strip()}{suffix}".replace("//", "/").strip()
    _, new = raw.split("=>", 1)
    return new.strip()


def _added_from_numstat(output: str) -> dict[str, int]:
    added: dict[str, int] = {}
    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added_field, _deleted, path_field = parts[0], parts[1], "\t".join(parts[2:])
        if added_field == "-":  # binary file
            continue
        path = _parse_numstat_path(path_field)
        added[path] = added.get(path, 0) + int(added_field)
    return added


def _added_from_untracked(repo: Path) -> dict[str, int]:
    out = _run_git(repo, ["ls-files", "--others", "--exclude-standard", "-z"])
    added: dict[str, int] = {}
    for rel in out.split("\0"):
        if not rel:
            continue
        file_path = repo / rel
        try:
            text = file_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue  # binary or unreadable; not counted
        if not text:
            added[rel] = 0
            continue
        added[rel] = text.count("\n") + (0 if text.endswith("\n") else 1)
    return added


def collect_added_lines(repo: Path, base_branch: str) -> dict[str, int]:
    """Added lines per path across committed, staged, unstaged and untracked work."""
    base = _resolve_base(repo, base_branch)
    tracked = _added_from_numstat(_run_git(repo, ["diff", "--numstat", base, "--"]))
    untracked = _added_from_untracked(repo)
    merged = dict(tracked)
    for path, count in untracked.items():
        merged[path] = merged.get(path, 0) + count
    return merged


def is_refactor(repo: Path, config: RatioConfig, *, flag: bool) -> bool:
    """True when the whole diff should be exempted as a pure refactor.

    Exempt when the ``--refactor`` flag is set, or when *every* commit subject in
    ``base..HEAD`` carries the configured refactor tag (a single tagged commit
    among untagged ones does not exempt).
    """
    if flag:
        return True
    base = _resolve_base(repo, config.base_branch)
    try:
        out = _run_git(repo, ["log", "--format=%s", f"{base}..HEAD"])
    except subprocess.CalledProcessError:
        return False
    subjects = [s for s in out.splitlines() if s.strip()]
    if not subjects:
        return False
    tag = config.refactor_tag.lower()
    return all(tag in subject.lower() for subject in subjects)


def check(repo: Path, config: RatioConfig, *, refactor_flag: bool = False) -> RatioResult:
    """Run the full check against a real repository."""
    exempted = is_refactor(repo, config, flag=refactor_flag)
    if exempted:
        return evaluate({}, config, exempted=True)
    added = collect_added_lines(repo, config.base_branch)
    return evaluate(added, config)


# --------------------------------------------------------------------------- #
# Config loading
# --------------------------------------------------------------------------- #
def load_config(config_path: Path | None, repo: Path) -> RatioConfig:
    """Load ``[tool.test_ratio]`` from an explicit TOML path or the repo pyproject."""
    path = config_path or (repo / "pyproject.toml")
    if not path.exists():
        return RatioConfig()
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    table = data.get("tool", {}).get("test_ratio", {}) if path.name == "pyproject.toml" else data
    if not isinstance(table, Mapping):
        return RatioConfig()
    return RatioConfig.from_mapping(table)


# --------------------------------------------------------------------------- #
# Coercion helpers
# --------------------------------------------------------------------------- #
def _matches_any(value: str, globs: Sequence[str]) -> bool:
    return any(fnmatch.fnmatchcase(value, glob) for glob in globs)


def _as_float(value: object, default: float) -> float:
    return (
        float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default
    )


def _as_str(value: object, default: str) -> str:
    return value if isinstance(value, str) else default


def _as_str_tuple(value: object, default: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)) and all(isinstance(item, str) for item in value):
        return tuple(value)
    return default


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--repo", type=Path, default=Path.cwd(), help="Repository root (default: cwd)."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="TOML config path (default: <repo>/pyproject.toml).",
    )
    parser.add_argument(
        "--base", default=None, help="Base branch to diff against (overrides config)."
    )
    parser.add_argument(
        "--target", type=float, default=None, help="Prod:test target ratio (overrides config)."
    )
    parser.add_argument(
        "--refactor", action="store_true", help="Exempt this diff as a pure refactor."
    )
    parser.add_argument("--quiet", action="store_true", help="Print nothing on success.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    repo: Path = args.repo
    config = load_config(args.config, repo)
    overrides: dict[str, object] = {}
    if args.base is not None:
        overrides["base_branch"] = args.base
    if args.target is not None:
        overrides["target_ratio"] = args.target
    if overrides:
        config = replace(config, **overrides)  # type: ignore[arg-type]

    result = check(repo, config, refactor_flag=args.refactor)
    if result.passed:
        if not args.quiet:
            print(result.message())
        return 0
    print(result.message(), file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
