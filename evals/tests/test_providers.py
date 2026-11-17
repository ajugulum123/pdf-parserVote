"""Tests for the fake-provider wiring that an eval document is run with."""

import asyncio

from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_core.parsers.invoice import InvoiceParser
from pdf_extract_evals import fixtures, providers
from pdf_extract_evals.dataset import GroundTruthDoc


def _invoice_doc() -> tuple[GroundTruthDoc, FieldSchema]:
    es = fixtures.build_eval_set()
    doc = next(d for d in es.documents if d.doc_id == "inv-003")
    return doc, es.schema_for(doc.doc_type)


def test_build_document_maps_pages_and_ids() -> None:
    doc, _ = _invoice_doc()
    document = providers.build_document(doc)
    assert document.document_id == "inv-003"
    assert document.client_id == doc.client_id
    assert document.pages[0].image_key == "inv-003/page-1.png"
    assert document.pages[0].text_layer == doc.pages[0].text_layer


def test_fake_deps_use_the_real_parser_and_priced_models() -> None:
    doc, schema = _invoice_doc()
    deps = providers.build_fake_deps(doc, schema)
    assert isinstance(deps.parser, InvoiceParser)
    # Default eval models carry names present in config/prices.yaml, so cost is real.
    assert deps.pricebook.get(deps.models.llm_a.model_name) is not None
    assert deps.pricebook.get(deps.models.judge.model_name) is not None


def test_review_queue_is_preloaded_with_the_ground_truth() -> None:
    doc, schema = _invoice_doc()
    deps = providers.build_fake_deps(doc, schema)

    async def go() -> None:
        from pdf_extract_core.review import review_item_id

        decision = await deps.review.await_decision(review_item_id("inv-003", "date"))
        assert decision.chosen_value == doc.ground_truth["date"]

    asyncio.run(go())


def test_preload_page_images_puts_bytes_under_each_key() -> None:
    doc, schema = _invoice_doc()
    deps = providers.build_fake_deps(doc, schema)

    async def go() -> bool:
        await providers.preload_page_images(deps.blob, doc)
        return await deps.blob.exists("inv-003/page-1.png")

    assert asyncio.run(go()) is True


def test_default_models_names_are_in_the_price_book() -> None:
    from pdf_extract_core.cost import load_price_book

    models = providers.default_models()
    book = load_price_book()
    assert book.get(models.llm_a.model_name) is not None
    assert book.get(models.llm_b.model_name) is not None
    assert book.get(models.judge.model_name) is not None
    assert models.llm_a.input_mode == "text"
    assert models.llm_b.input_mode == "image"


def test_build_fake_deps_honors_custom_models_and_pricebook() -> None:
    from pdf_extract_core.testing import samples

    doc, schema = _invoice_doc()
    models = samples.make_model_config()
    book = samples.make_price_book()
    deps = providers.build_fake_deps(doc, schema, models=models, pricebook=book)
    assert deps.models is models
    assert deps.pricebook is book
