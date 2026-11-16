# scripts/ — repo tooling

## `test_ratio.py` — production-to-test line-ratio checker

A stdlib-only, typed, config-driven checker that keeps production code from outgrowing test
code. It counts **added** lines in the current diff and verifies the production:test ratio.

### What it counts
- Committed changes on this branch vs the base branch (via `git merge-base`), plus staged,
  unstaged and untracked files.
- Each changed path is classified, in precedence order **exempt → forced-production → test → production**:
  - **exempt:** docs (`*.md`), config (`*.toml`, `*.yaml`/`*.yml`, `*.cfg`/`*.ini`, `*.json`),
    lockfiles (`*.lock`), IaC (`*.tf`), `.python-version`, `.gitignore`, and `**/migrations/**`.
  - **forced-production:** paths in `force_prod_globs` (e.g. `scripts/test_ratio.py`, which is
    named like a test but is production code).
  - **test:** anything under a `tests/` directory, or matching `test_*.py`, `*_test.py`,
    `*.test.ts`, `*.spec.ts`.
  - **production:** everything else — including `scripts/**` and `evals/**`.

### Pass / fail
- **Pass (exit 0):** production added lines ≤ `target_ratio` × test added lines, or nothing
  countable changed, or the diff is a pure refactor.
- **Fail (exit 2):** production outgrows tests. A message on stderr names the observed ratio
  and lists the production files that changed without enough tests.
- Exit code `1` is never used (Claude Code treats it as a non-blocking error).

### Refactor exemption
Pass `--refactor`, or tag **every** commit in `base..HEAD` with `[refactor]` (one tagged
commit among untagged ones does not exempt).

### Configuration
Values come from `[tool.test_ratio]` in the repo `pyproject.toml` (or `--config <file>`),
with `--base` and `--target` CLI overrides. No project-specific values are hardcoded in the
module, so it is portable to other repositories. Keys: `target_ratio`, `base_branch`,
`refactor_tag`, `exempt_globs`, `test_dir_names`, `test_file_globs`, `force_prod_globs`.

### Run it
```
uv run python scripts/test_ratio.py --repo . --base main
uv run python scripts/test_ratio.py --repo . --refactor     # exempt a pure refactor
```

## `stop_hook.py` — Claude Code Stop hook

Wraps `test_ratio.py` as a Stop hook (wired in `.claude/settings.json`). It reads the hook
payload on stdin, runs the ratio check, and:
- **exit 0** when the ratio passes (and clears the retry counter);
- **exit 2** when it fails, feeding the message back on stderr to block the stop.

To avoid looping forever it keeps a retry counter outside tracked files
(`"$CLAUDE_PROJECT_DIR"/.git/.pdf_extract_stop_hook_retries` by default). It reads
`stop_hook_active` to start each stop cycle fresh, increments the counter on each block, and
after the limit (default **3**, override `TEST_RATIO_RETRY_LIMIT`) releases the stop with a
warning printed for the user. The counter resets on every pass and on release.
