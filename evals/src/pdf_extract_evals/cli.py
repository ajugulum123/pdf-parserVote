"""Command-line entrypoints for the eval and calibration scripts.

``run`` evaluates the eval set (accuracy, escalation, human-review, cost, baseline) and
draws the audit sample; ``calibrate`` sweeps triage thresholds over the labeled page set.
Both write Markdown to an output directory (never committed) and print the paths. Runs use
fake providers by default; ``--providers real`` wires the live adapters (keys required).
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_core.pipeline import PipelineDeps
from pdf_extract_core.pricing import PriceBook
from pdf_extract_evals import fixtures, report
from pdf_extract_evals.audit_sample import sample_audit
from pdf_extract_evals.calibration import calibrate
from pdf_extract_evals.dataset import EvalSet, GroundTruthDoc, load_eval_set, load_labeled_pages
from pdf_extract_evals.runner import DepsFactory, fake_deps_factory, run_eval

_DEFAULT_OUT = Path("evals/output")
_DEFAULT_EVAL_SET = Path("evals/datasets/eval_set.json")
_DEFAULT_PAGES = Path("evals/datasets/labeled_pages.json")


def _real_factory() -> DepsFactory:
    """A deps factory over the live adapters; raises a clear error without API keys."""
    from pdf_extract_evals import providers, real_providers

    deps = real_providers.build_real_deps()  # validates keys/paths up front

    async def factory(doc: GroundTruthDoc, schema: FieldSchema, book: PriceBook) -> PipelineDeps:
        await providers.preload_page_images(deps.blob, doc)
        return deps

    return factory


def _load_eval_set(path: Path) -> EvalSet:
    return fixtures.build_eval_set() if not path.exists() else load_eval_set(path)


def run_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate the extraction pipeline.")
    parser.add_argument("--dataset", type=Path, default=_DEFAULT_EVAL_SET)
    parser.add_argument("--out", type=Path, default=_DEFAULT_OUT)
    parser.add_argument("--providers", choices=("fake", "real"), default="fake")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    eval_set = _load_eval_set(args.dataset)
    factory = fake_deps_factory if args.providers == "fake" else _real_factory()
    run_report, audits = asyncio.run(run_eval(eval_set, make_deps=factory))
    sample = sample_audit(audits, seed=args.seed)

    run_path = report.write_run_report(run_report, args.out)
    sample_path = report.write_audit_sample(sample, args.out)
    print(f"wrote {run_path}")
    print(f"wrote {sample_path}")
    return 0


def calibrate_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate triage thresholds.")
    parser.add_argument("--pages", type=Path, default=_DEFAULT_PAGES)
    parser.add_argument("--out", type=Path, default=_DEFAULT_OUT)
    parser.add_argument("--fixtures-root", type=Path, default=fixtures.TRIAGE_FIXTURES_DIR)
    args = parser.parse_args(argv)

    page_set = (
        fixtures.build_labeled_pages()
        if not args.pages.exists()
        else load_labeled_pages(args.pages)
    )
    cal = calibrate(page_set, fixtures_root=args.fixtures_root)
    path = report.write_calibration_report(cal, args.out)
    print(f"wrote {path}")
    print(f"recommended messy threshold: {cal.recommended_threshold:.2f}")
    return 0
