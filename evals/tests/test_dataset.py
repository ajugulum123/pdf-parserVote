"""Tests for the eval-set and labeled-page-set formats and their JSON round-trip."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from pdf_extract_evals import fixtures
from pdf_extract_evals.dataset import (
    EvalSet,
    GroundTruthDoc,
    LabeledPage,
    LabeledPageSet,
    PageLabel,
    PageSpec,
    dump_json,
    load_eval_set,
    load_labeled_pages,
)


def test_labeled_page_requires_exactly_one_source() -> None:
    with pytest.raises(ValidationError):
        LabeledPage(page_id="p", label=PageLabel.CLEAN)  # neither source
    with pytest.raises(ValidationError):
        LabeledPage(page_id="p", label=PageLabel.CLEAN, pdf_fixture="a.pdf", text_layer="x")
    # Either one alone is valid.
    assert LabeledPage(page_id="p", label=PageLabel.CLEAN, text_layer="x").text_layer == "x"
    assert LabeledPage(page_id="p", label=PageLabel.MESSY, pdf_fixture="a.pdf").page_index == 0


def test_labeled_page_set_rejects_empty() -> None:
    with pytest.raises(ValidationError):
        LabeledPageSet(pages=())


def test_ground_truth_doc_requires_a_page() -> None:
    with pytest.raises(ValidationError):
        GroundTruthDoc(doc_id="d", doc_type="invoice", client_id="c", pages=(), ground_truth={})


def test_eval_set_rejects_document_with_unknown_doc_type() -> None:
    es = fixtures.build_eval_set()
    bad = es.documents[0].model_copy(update={"doc_type": "nonexistent"})
    with pytest.raises(ValidationError):
        EvalSet(schemas=es.schemas, documents=(bad,))


def test_eval_set_schema_lookup() -> None:
    es = fixtures.build_eval_set()
    assert es.schema_for("invoice").doc_type == "invoice"
    with pytest.raises(KeyError):
        es.schema_for("missing")


def test_eval_set_json_round_trip(tmp_path: Path) -> None:
    es = fixtures.build_eval_set()
    path = dump_json(es, tmp_path / "eval_set.json")
    assert load_eval_set(path) == es


def test_labeled_pages_json_round_trip(tmp_path: Path) -> None:
    pages = fixtures.build_labeled_pages()
    path = dump_json(pages, tmp_path / "pages.json")
    assert load_labeled_pages(path) == pages


def test_page_spec_defaults() -> None:
    spec = PageSpec(page_number=1, text_layer="hello")
    assert (spec.image_width, spec.image_height, spec.dpi) == (1700, 2200, 200)
    assert spec.image_key is None


def test_voter_responses_default_to_empty() -> None:
    doc = GroundTruthDoc(
        doc_id="d",
        doc_type="invoice",
        client_id="c",
        pages=(PageSpec(page_number=1, text_layer="x"),),
        ground_truth={"a": "1"},
    )
    assert doc.voters.llm_a == {}
    assert doc.voters.llm_b == {}
    assert doc.voters.judge == {}


def test_dump_json_creates_missing_parent_dirs(tmp_path: Path) -> None:
    pages = fixtures.build_labeled_pages()
    nested = tmp_path / "a" / "b" / "pages.json"
    out = dump_json(pages, nested)
    assert out.is_file()
    assert load_labeled_pages(out) == pages


def test_page_label_enum_values() -> None:
    assert PageLabel.CLEAN.value == "clean"
    assert PageLabel.MESSY.value == "messy"
