<!-- Thanks for contributing to pdf-extract. Keep PRs focused. -->

## What & why

<!-- What does this change and why? Link any related issue (e.g. Closes #123). -->

## How verified

<!-- Commands you ran and what you observed. -->

- [ ] `uv run ruff check .` and `uv run ruff format --check .`
- [ ] `uv run mypy packages scripts examples`
- [ ] `uv run pytest`
- [ ] `uv run python scripts/test_ratio.py --repo . --base main` (2:1 or better)

## Checklist

- [ ] The core still imports **no vendor SDK** (provider-specific code lives in an adapter).
- [ ] New adapters reuse the shared `pdf_extract_core.testing.conformance` suite.
- [ ] No secrets, and no live network calls in tests (recorded/synthetic fixtures only).
- [ ] New third-party dependency versions are pinned.
- [ ] `CHANGELOG.md` updated under *Unreleased* for user-facing changes.
- [ ] Pure refactors are tagged `[refactor]`.
