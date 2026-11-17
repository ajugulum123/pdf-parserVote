"""Tests for the shared example wiring helpers."""

from __future__ import annotations

import asyncio

from pdf_extract_core import (
    Document,
    InvoiceParser,
    PipelineDeps,
    VotingPolicy,
    document_id,
)
from pdf_extract_core.testing.samples import SAMPLE_IMAGE_BYTES

from pdf_extract_examples._wiring import make_deps, seed_page_images, single_page_document


def test_make_deps_returns_pipeline_deps_with_configured_voters() -> None:
    values_a: dict[str, str | None] = {"field": "A"}
    values_b: dict[str, str | None] = {"field": "B"}
    deps = make_deps(values_a=values_a, values_b=values_b, parser=InvoiceParser())

    assert isinstance(deps, PipelineDeps)
    assert deps.parser is not None
    assert isinstance(deps.policy, VotingPolicy)
    # The two voters are distinct objects with distinct roles.
    assert deps.llm_a is not deps.llm_b
    assert deps.llm_a.model_version().role == "llm_a"
    assert deps.llm_b.model_version().role == "llm_b"


def test_make_deps_defaults_parser_to_none_and_policy_to_default() -> None:
    deps = make_deps(values_a={}, values_b={})
    assert deps.parser is None
    assert deps.policy.skip_second_voter_on_clean == VotingPolicy().skip_second_voter_on_clean


def test_make_deps_accepts_a_custom_policy() -> None:
    policy = VotingPolicy(skip_second_voter_on_clean=False)
    deps = make_deps(values_a={}, values_b={}, policy=policy)
    assert deps.policy is policy


def test_single_page_document_is_content_addressed() -> None:
    doc = single_page_document("hello world", client_id="acme", pdf_bytes=b"%PDF-xyz")

    assert isinstance(doc, Document)
    assert doc.document_id == document_id(b"%PDF-xyz")
    assert doc.client_id == "acme"
    assert len(doc.pages) == 1
    page = doc.pages[0]
    assert page.text_layer == "hello world"
    assert page.image_key == "acme/page-1.png"
    assert page.page_number == 1


def test_seed_page_images_stores_a_placeholder_per_page() -> None:
    deps = make_deps(values_a={}, values_b={})
    doc = single_page_document("text", client_id="acme", pdf_bytes=b"%PDF-1")

    async def run() -> bytes:
        await seed_page_images(deps.blob, doc)
        assert doc.pages[0].image_key is not None
        return await deps.blob.get(doc.pages[0].image_key)

    stored = asyncio.run(run())
    assert stored == SAMPLE_IMAGE_BYTES


def test_seed_page_images_is_safe_with_no_image_key() -> None:
    deps = make_deps(values_a={}, values_b={})
    # A document with no pages has nothing to seed; this must not raise.
    doc = single_page_document("text", client_id="acme", pdf_bytes=b"%PDF-1")
    empty = doc.model_copy(update={"pages": ()})
    asyncio.run(seed_page_images(deps.blob, empty))
