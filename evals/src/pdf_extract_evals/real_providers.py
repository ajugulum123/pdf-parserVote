"""The ``--providers real`` switch: wire the pipeline to the live adapter packages.

Eval runs default to fake providers (no keys, no network — see
:mod:`pdf_extract_evals.providers`). Once API keys exist, this builds the same
:class:`~pdf_extract_core.pipeline.PipelineDeps` from the concrete adapters instead, driven
entirely by the documented environment variables:

* model/provider names — ``PDF_EXTRACT_LLM_A/LLM_B/JUDGE _PROVIDER`` and ``_MODEL``
  (via :func:`pdf_extract_core.env.load_model_config`);
* API keys — ``ANTHROPIC_API_KEY`` (Sonnet voter + Opus judge), ``GEMINI_API_KEY`` (image
  voter), read by the adapters themselves at construction;
* local I/O — ``PDF_EXTRACT_BLOB_DIR`` (blob store), ``PDF_EXTRACT_SQLITE_PATH`` (records),
  ``TESSERACT_CMD`` (OCR binary).

The adapter packages are an optional dependency (``pdf-extract-evals[real]``); they are
imported lazily so a fake run needs none of them. Any missing key or path surfaces as the
adapter's own clear error. This module makes no network call itself, and nothing here runs
in the test suite.
"""

from __future__ import annotations

from collections.abc import Mapping

from pdf_extract_core.cost import load_price_book
from pdf_extract_core.env import load_model_config
from pdf_extract_core.models.config import ModelConfig, ModelRole
from pdf_extract_core.parsers.invoice import InvoiceParser
from pdf_extract_core.pipeline import PipelineDeps
from pdf_extract_core.pricing import PriceBook
from pdf_extract_core.voting.policy import VotingPolicy


def build_real_deps(
    env: Mapping[str, str] | None = None,
    *,
    models: ModelConfig | None = None,
    pricebook: PriceBook | None = None,
    policy: VotingPolicy | None = None,
) -> PipelineDeps:
    """Wire :class:`PipelineDeps` from the live adapter packages and the environment.

    Requires ``pdf-extract-evals[real]`` to be installed and the documented environment
    variables (and API keys) to be set; the adapters raise a clear error otherwise.
    """
    from pdf_extract_blobstore_local import LocalBlobStore
    from pdf_extract_reviewqueue_memory import InMemoryReviewQueue

    from pdf_extract_llm_anthropic import AnthropicLlmProvider
    from pdf_extract_llm_gemini import GeminiLlmProvider
    from pdf_extract_ocr_tesseract import TesseractOcrEngine
    from pdf_extract_recordstore_sql import SqliteRecordStore

    config = models or load_model_config(env)
    blob = LocalBlobStore()
    return PipelineDeps(
        ocr=TesseractOcrEngine(),
        llm_a=AnthropicLlmProvider.from_spec(config.llm_a, role=ModelRole.LLM_A.value),
        llm_b=GeminiLlmProvider(config.llm_b, role=ModelRole.LLM_B.value, blob_store=blob),
        judge=AnthropicLlmProvider.from_spec(config.judge, role=ModelRole.JUDGE.value),
        blob=blob,
        record=SqliteRecordStore.from_env(env),
        review=InMemoryReviewQueue(),
        pricebook=pricebook or load_price_book(),
        models=config,
        parser=InvoiceParser(),
        policy=policy or VotingPolicy(),
    )
