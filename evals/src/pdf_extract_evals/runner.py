"""Run the eval set through the real pipeline and score the results.

For each document the real :func:`pdf_extract_core.pipeline.run` executes end to end with
fake providers (programmed from recorded responses), producing a genuine
:class:`~pdf_extract_core.models.audit.AuditRecord` — so accuracy, escalation, human-review
and cost are measured on the actual pipeline, not a reimplementation. Alongside each field
the single-model **baseline** (LLM A alone) is scored against the same ground truth. Values
are compared after the gate's normalization, so formatting differences never count as errors.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from pdf_extract_core.cost import load_price_book
from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import FieldDecision
from pdf_extract_core.models.schema import FieldSchema, FieldSpec
from pdf_extract_core.normalize import NormalizationConfig, normalize
from pdf_extract_core.pipeline import PipelineDeps, run
from pdf_extract_core.pricing import PriceBook
from pdf_extract_core.voting.policy import VotingPolicy
from pdf_extract_evals import providers
from pdf_extract_evals.dataset import EvalSet, GroundTruthDoc
from pdf_extract_evals.metrics import DocEval, FieldEval, RunReport

# Builds the adapters for one document; the default is the keyless fake wiring, and the
# ``--providers real`` switch supplies a factory over the live adapters instead.
DepsFactory = Callable[[GroundTruthDoc, FieldSchema, PriceBook], Awaitable[PipelineDeps]]


async def fake_deps_factory(
    doc: GroundTruthDoc, schema: FieldSchema, book: PriceBook
) -> PipelineDeps:
    """Fake deps for ``doc`` with its page images preloaded (keyless; the tested default)."""
    deps = providers.build_fake_deps(doc, schema, pricebook=book)
    await providers.preload_page_images(deps.blob, doc)
    return deps


def _norm(value: str | None, spec: FieldSpec, config: NormalizationConfig) -> str | None:
    return normalize(value, spec, config) if value is not None else None


def _matches(
    expected: str | None, actual: str | None, spec: FieldSpec, cfg: NormalizationConfig
) -> bool:
    return _norm(expected, spec, cfg) == _norm(actual, spec, cfg)


def _field_eval(
    doc: GroundTruthDoc,
    spec: FieldSpec,
    decision: FieldDecision,
    cfg: NormalizationConfig,
) -> FieldEval:
    expected = doc.ground_truth.get(spec.name)
    baseline = doc.voters.llm_a.get(spec.name)
    return FieldEval(
        doc_id=doc.doc_id,
        doc_type=doc.doc_type,
        field_name=spec.name,
        critical=spec.critical,
        expected=expected,
        predicted=decision.final_value,
        path=decision.path,
        correct=_matches(expected, decision.final_value, spec, cfg),
        baseline_predicted=baseline,
        baseline_correct=_matches(expected, baseline, spec, cfg),
    )


async def _eval_document(
    doc: GroundTruthDoc,
    eval_set: EvalSet,
    pricebook: PriceBook,
    policy: VotingPolicy,
    make_deps: DepsFactory,
) -> tuple[DocEval, AuditRecord]:
    schema = eval_set.schema_for(doc.doc_type)
    deps = await make_deps(doc, schema, pricebook)
    audit = await run(providers.build_document(doc), schema, deps)
    by_name = {fd.field_name: fd for fd in audit.field_decisions}
    fields = tuple(
        _field_eval(doc, schema.field(name), by_name[name], policy.normalization)
        for name in schema.field_names
    )
    return DocEval(
        doc_id=doc.doc_id, doc_type=doc.doc_type, cost=audit.total_cost, fields=fields
    ), audit


async def run_eval(
    eval_set: EvalSet,
    *,
    pricebook: PriceBook | None = None,
    policy: VotingPolicy | None = None,
    make_deps: DepsFactory | None = None,
) -> tuple[RunReport, tuple[AuditRecord, ...]]:
    """Run every document and return the scored report plus the raw audit records.

    ``make_deps`` defaults to :func:`fake_deps_factory` (keyless); pass a factory over the
    live adapters to evaluate against real providers.
    """
    policy = policy or VotingPolicy()
    book = pricebook or load_price_book()
    factory = make_deps or fake_deps_factory
    docs: list[DocEval] = []
    audits: list[AuditRecord] = []
    for doc in eval_set.documents:
        doc_eval, audit = await _eval_document(doc, eval_set, book, policy, factory)
        docs.append(doc_eval)
        audits.append(audit)
    return RunReport(documents=tuple(docs)), tuple(audits)
