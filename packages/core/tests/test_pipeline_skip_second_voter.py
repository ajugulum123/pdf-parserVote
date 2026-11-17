"""The second LLM voter is skipped on a clean page when the parser and LLM A agree.

This is the biggest cost lever, so it is covered directly: the skip happens only on a
clean page with full parser coverage and agreement, and LLM B is otherwise always called.
"""

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime

from pdf_extract_core.adapters.llm import ExtractResult
from pdf_extract_core.models.audit import ComponentVersion
from pdf_extract_core.models.config import InputMode
from pdf_extract_core.models.document import (
    Document,
    Page,
    TriageBand,
    TriageResult,
    document_id,
)
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_core.pipeline import PipelineDeps, run
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_core.voting.policy import VotingPolicy

DOC_ID = document_id(b"skip")
IMAGE_KEY = "docs/skip/page-1.png"


class CountingProvider(FakeLlmProvider):
    """A fake provider that records how many times ``extract`` is called."""

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self.extract_calls = 0

    async def extract(
        self, page: Page, schema: FieldSchema, input_mode: InputMode
    ) -> ExtractResult:
        self.extract_calls += 1
        return await super().extract(page, schema, input_mode)


class FixedParser:
    """A deterministic parser that returns the same values for every document."""

    doc_type = "invoice"

    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    def parse(self, document: Document, schema: FieldSchema) -> dict[str, str]:
        return {k: v for k, v in self._values.items() if k in schema.field_names}


def _schema() -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(
                name="invoice_number",
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="total",
                type=FieldType.CURRENCY,
                normalization=Normalization.CURRENCY,
                critical=True,
            ),
        ),
    )


def _document(*, clean: bool) -> Document:
    page = Page(
        page_number=1,
        image_key=IMAGE_KEY,
        image_width=1000,
        image_height=1400,
        dpi=150,
        text_layer="Invoice INV-42 Total: $1,250.00",
        ocr=samples.make_ocr_result() if clean else None,
        triage=TriageResult(
            band=TriageBand.CLEAN if clean else TriageBand.MESSY, score=0.1, reason="t"
        ),
    )
    return Document(
        document_id=DOC_ID,
        client_id="c",
        pages=(page,),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _run(
    *,
    clean: bool,
    parser_values: dict[str, str],
    a_values: Mapping[str, str | None],
    policy: VotingPolicy | None = None,
) -> tuple[CountingProvider, CountingProvider]:
    llm_a = CountingProvider(role="llm_a", model_name="claude-sonnet-5-5", values=a_values)
    llm_b = CountingProvider(
        role="llm_b",
        model_name="gemini-sample",
        values={"invoice_number": "INV-42", "total": "$1,250.00"},
    )
    deps = PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=llm_a,
        llm_b=llm_b,
        judge=FakeLlmProvider(role="judge", model_name="claude-opus-5-5"),
        blob=FakeBlobStore(),
        record=FakeRecordStore(),
        review=FakeReviewQueue(),
        pricebook=samples.make_price_book(),
        models=samples.make_model_config(),
        pdf_library=ComponentVersion(name="pymupdf", version="1.24.0"),
        parser=FixedParser(parser_values),
        policy=policy if policy is not None else VotingPolicy(),
    )

    async def go() -> None:
        await deps.blob.put(IMAGE_KEY, b"png", "image/png")
        await run(_document(clean=clean), _schema(), deps)

    asyncio.run(go())
    return llm_a, llm_b


AGREE = {"invoice_number": "INV-42", "total": "$1,250.00"}


def test_clean_page_full_agreement_skips_second_voter() -> None:
    llm_a, llm_b = _run(clean=True, parser_values=AGREE, a_values=AGREE)
    assert llm_a.extract_calls == 1
    assert llm_b.extract_calls == 0


def test_messy_page_always_calls_second_voter() -> None:
    llm_a, llm_b = _run(clean=False, parser_values=AGREE, a_values=AGREE)
    assert llm_a.extract_calls == 1
    assert llm_b.extract_calls == 1


def test_clean_page_disagreement_calls_second_voter() -> None:
    # Parser and LLM A disagree on the total → B is a needed tiebreaker.
    a_values = {"invoice_number": "INV-42", "total": "$1,299.00"}
    _, llm_b = _run(clean=True, parser_values=AGREE, a_values=a_values)
    assert llm_b.extract_calls == 1


def test_clean_page_partial_parser_coverage_calls_second_voter() -> None:
    # Parser misses `total` → cannot skip B.
    _, llm_b = _run(clean=True, parser_values={"invoice_number": "INV-42"}, a_values=AGREE)
    assert llm_b.extract_calls == 1


def test_skip_disabled_by_policy_calls_second_voter() -> None:
    policy = VotingPolicy(skip_second_voter_on_clean=False)
    _, llm_b = _run(clean=True, parser_values=AGREE, a_values=AGREE, policy=policy)
    assert llm_b.extract_calls == 1
