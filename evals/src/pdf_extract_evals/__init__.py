"""Evaluation and calibration harness for the pdf-extract pipeline.

The public surface: the dataset formats (:mod:`~pdf_extract_evals.dataset`), the fixture
builders (:mod:`~pdf_extract_evals.fixtures`), the eval runner and its metrics
(:mod:`~pdf_extract_evals.runner`, :mod:`~pdf_extract_evals.metrics`), triage calibration
(:mod:`~pdf_extract_evals.calibration`), the periodic audit sample
(:mod:`~pdf_extract_evals.audit_sample`) and the Markdown reporters
(:mod:`~pdf_extract_evals.report`). Runs use fake providers by default; the live switch is
:func:`~pdf_extract_evals.real_providers.build_real_deps`.
"""

from pdf_extract_evals.audit_sample import AuditSample, sample_audit
from pdf_extract_evals.calibration import CalibrationReport, calibrate
from pdf_extract_evals.dataset import (
    EvalSet,
    GroundTruthDoc,
    LabeledPage,
    LabeledPageSet,
    PageLabel,
    PageSpec,
    VoterResponses,
    load_eval_set,
    load_labeled_pages,
)
from pdf_extract_evals.metrics import DocEval, FieldEval, Rate, RunReport, RunSummary
from pdf_extract_evals.runner import run_eval

__all__ = [
    "AuditSample",
    "CalibrationReport",
    "DocEval",
    "EvalSet",
    "FieldEval",
    "GroundTruthDoc",
    "LabeledPage",
    "LabeledPageSet",
    "PageLabel",
    "PageSpec",
    "Rate",
    "RunReport",
    "RunSummary",
    "VoterResponses",
    "calibrate",
    "load_eval_set",
    "load_labeled_pages",
    "run_eval",
    "sample_audit",
]
