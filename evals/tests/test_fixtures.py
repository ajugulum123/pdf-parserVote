"""Tests that the committed fixture set is valid and exercises every decision path."""

from pathlib import Path

from pdf_extract_evals import fixtures
from pdf_extract_evals.dataset import PageLabel


def test_eval_set_documents_reference_known_schemas() -> None:
    es = fixtures.build_eval_set()
    types = {s.doc_type for s in es.schemas}
    assert {d.doc_type for d in es.documents} <= types
    assert {"invoice", "receipt"} <= types


def test_every_ground_truth_field_is_in_its_schema() -> None:
    es = fixtures.build_eval_set()
    for doc in es.documents:
        schema_fields = set(es.schema_for(doc.doc_type).field_names)
        assert set(doc.ground_truth) <= schema_fields


def test_fixture_set_covers_escalation_and_human_paths() -> None:
    # inv-003 drives a judge-accept (total) and a judge→human (date); rcpt-002 another judge.
    es = fixtures.build_eval_set()
    by_id = {d.doc_id: d for d in es.documents}
    assert by_id["inv-003"].voters.judge["total"] == "$500.00"
    assert by_id["inv-003"].voters.judge["date"] is None  # judge answers none → human
    assert by_id["rcpt-002"].voters.judge["total"] == "$30.00"


def test_labeled_pages_have_both_sources_and_both_labels() -> None:
    pages = fixtures.build_labeled_pages()
    assert any(p.pdf_fixture is not None for p in pages.pages)
    assert any(p.text_layer is not None for p in pages.pages)
    labels = {p.label for p in pages.pages}
    assert labels == {PageLabel.CLEAN, PageLabel.MESSY}


def test_triage_fixture_pdfs_referenced_exist() -> None:
    pages = fixtures.build_labeled_pages()
    for page in pages.pages:
        if page.pdf_fixture is not None:
            assert (fixtures.TRIAGE_FIXTURES_DIR / page.pdf_fixture).is_file()


def test_write_fixtures_emits_both_files(tmp_path: Path) -> None:
    eval_path, pages_path = fixtures.write_fixtures(tmp_path)
    assert eval_path.is_file() and pages_path.is_file()
    assert eval_path.read_text(encoding="utf-8").startswith("{")
