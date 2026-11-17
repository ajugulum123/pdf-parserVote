"""Build the core :class:`PipelineDeps` the service drives a run with.

Keyless/local mode wires the in-memory fakes shipped in ``pdf_extract_core.testing`` for
OCR, the two LLM voters, the judge, the blob store and the record store, plus the real
:class:`InMemoryReviewQueue` so the HTTP layer can suspend on and later resolve human
review. The voters' scripted outputs come from a :class:`ProviderScript`; the voting and
judge decisions themselves stay entirely in the core. Real provider adapters (wired from
the environment once API keys exist) can replace the fakes without touching this seam.
"""

from pdf_extract_reviewqueue_memory import InMemoryReviewQueue

from pdf_extract_core import PipelineDeps
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
)
from pdf_extract_core.validation import ValidationRuleSet
from pdf_extract_service.models import ProviderScript


def build_keyless_deps(
    script: ProviderScript,
    review: InMemoryReviewQueue,
    ruleset: ValidationRuleSet | None = None,
) -> tuple[PipelineDeps, FakeBlobStore]:
    """Assemble fake-backed :class:`PipelineDeps` plus the blob store to seed.

    The blob store is returned so the caller can seed page/PDF blobs before the run starts;
    it is the same instance the pipeline reads from.
    """
    models = samples.make_model_config()
    blob = FakeBlobStore()
    deps = PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=FakeLlmProvider(
            role="llm_a",
            provider=models.llm_a.provider,
            model_name=models.llm_a.model_name,
            values=dict(script.llm_a.values),
            snippets=dict(script.llm_a.snippets),
        ),
        llm_b=FakeLlmProvider(
            role="llm_b",
            provider=models.llm_b.provider,
            model_name=models.llm_b.model_name,
            values=dict(script.llm_b.values),
            snippets=dict(script.llm_b.snippets),
        ),
        judge=FakeLlmProvider(
            role="judge",
            provider=models.judge.provider,
            model_name=models.judge.model_name,
            judge_accepts=script.judge.accepts,
        ),
        blob=blob,
        record=FakeRecordStore(),
        review=review,
        pricebook=samples.make_price_book(),
        models=models,
        ruleset=ruleset if ruleset is not None else ValidationRuleSet(),
    )
    return deps, blob
