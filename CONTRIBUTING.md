# Contributing to pdf-extract

Thanks for your interest in `pdf-extract`. This guide covers the development setup, the checks
every change must pass, and the conventions that keep the codebase navigable.

> **License note:** the open-source license (Apache-2.0 or MIT) is still being chosen, so there
> is no `LICENSE` file yet and nothing is published to PyPI. By contributing you agree your
> contribution may be released under whichever of those two licenses is selected. See the
> README's License section.

## Development setup

This is a [uv](https://docs.astral.sh/uv/) workspace (Python 3.11+). The root `pyproject.toml`
picks up every member under `packages/*`, plus `examples` and `evals`.

```bash
uv sync --all-packages   # create the venv and install the workspace + dev tooling
```

## Checks (run before every PR)

All five must pass; CI runs the same set on every pull request.

```bash
uv run ruff check .                  # lint
uv run ruff format --check .         # formatting
uv run mypy packages scripts examples   # strict type checking
uv run pytest                        # tests
uv run python scripts/test_ratio.py --repo . --base main   # 2:1 prod:test ratio
```

`uv run ruff format .` and `uv run ruff check --fix .` apply the mechanical fixes.

## The 2:1 prod-to-test rule

Added production lines in a diff must stay within **2×** the added test lines (a ratio of
**2:1 or better**). `scripts/test_ratio.py` enforces it and runs as a Claude Code **Stop hook**
and in CI. Docs, config, lockfiles, migrations and generated/IaC files are exempt;
`scripts/**`, `evals/**` and `examples/**` count as **production**; `tests/`, `test_*.py`,
`*_test.py`, `*.test.ts` and `*.spec.ts` count as **tests**. A pure refactor is exempted with
`--refactor` or a `[refactor]` tag on every commit in the range. See `scripts/README.md`.

Prefer tests that check real behavior (a produced `AuditRecord`, a decision path, a grounding
result) over trivial assertions.

## Architecture rules

These are non-negotiable because they are the point of the project:

- **The core imports no vendor SDK.** OCR, LLM, storage and review are adapters behind the
  `pdf_extract_core.adapters` Protocols. Anything provider-specific lives in its own package.
- **Reuse the shared conformance suites.** A new adapter package subclasses the matching suite
  in `pdf_extract_core.testing.conformance` so it is held to the same contract the fakes pass.
- **Treat all document and email content as untrusted data.** It flows into prompts but must
  never grant tools or change pipeline behavior; extraction models return values only.
- **No secrets** in code, tests, fixtures or committed `.env` files. Read environment variables
  by their fixed names (see `.env.example`); secrets come from the environment / a secret store.
- **No live network calls in tests.** Use recorded or hand-written response fixtures and the
  shipped in-memory fakes.
- **Determinism:** pin OCR engine and PDF library versions; they are recorded in every audit
  record. **Prices change:** never hardcode model prices in logic — keep them in the dated
  `config/prices.yaml`.

## Adding a new package

Each package is a uv workspace member with: its own `pyproject.toml` (pinned third-party
dependency versions), a `src/` layout, a `py.typed` marker, a `tests/` directory, and a short
`README.md` stating what it does and what it needs. Add its `src` path to the root `ruff.src`
and `mypy.mypy_path`, and keep `tests/` discoverable by pytest.

## Folder conventions

One concern per folder, grouped by feature/domain rather than by file type. Put new files where
the existing structure says they belong; create a new folder only when none fits, and name it
for what it contains.

## Commits and pull requests

- Use clear, scoped commit subjects (e.g. `feat(core): …`, `fix(llm-gemini): …`,
  `test(evals): …`, `docs: …`). Tag pure refactors `[refactor]`.
- Keep PRs focused; describe what changed and how you verified it (see the PR template).
- Follow [semantic versioning](https://semver.org/); user-facing changes get a `CHANGELOG.md`
  entry under *Unreleased*.

## Reporting bugs and requesting features

Use the issue templates under `.github/ISSUE_TEMPLATE`. For anything touching document handling,
**never paste real client documents or secrets** — reduce to a minimal synthetic reproduction.
