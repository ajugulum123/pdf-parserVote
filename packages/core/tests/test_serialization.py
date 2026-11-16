"""Every domain type must survive a JSON round-trip.

The record store persists these as JSON and the LLM structured-output path produces
them, so stable (de)serialization is load-bearing, not cosmetic.
"""

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.config import ModelConfig
from pdf_extract_core.models.decision import FieldDecision
from pdf_extract_core.models.document import Document, OcrResult
from pdf_extract_core.models.geometry import BoundingBox, CoordSpace
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.pricing import PriceBook
from pdf_extract_core.testing import samples


def test_bounding_box_roundtrip() -> None:
    box = BoundingBox(x0=1, y0=2, x1=3, y1=4, space=CoordSpace.PDF_POINTS)
    assert BoundingBox.model_validate_json(box.model_dump_json()) == box


def test_document_roundtrip() -> None:
    doc = samples.make_document()
    restored = Document.model_validate_json(doc.model_dump_json())
    assert restored == doc
    assert restored.pages[0].ocr is not None


def test_ocr_result_roundtrip() -> None:
    result = samples.make_ocr_result()
    restored = OcrResult.model_validate_json(result.model_dump_json())
    assert restored == result
    assert restored.mean_confidence == result.mean_confidence


def test_schema_roundtrip() -> None:
    schema = samples.make_schema()
    restored = FieldSchema.model_validate_json(schema.model_dump_json())
    assert restored == schema
    assert restored.field_names == schema.field_names


def test_vote_roundtrip() -> None:
    value_vote = Vote.value(VoteSource.LLM_A, "INV-42", "inv-42", page_number=1)
    abstain_vote = Vote.abstain(VoteSource.PARSER, "no match")
    for vote in (value_vote, abstain_vote):
        assert Vote.model_validate_json(vote.model_dump_json()) == vote


def test_field_decision_roundtrip() -> None:
    decision = samples.make_field_decision()
    restored = FieldDecision.model_validate_json(decision.model_dump_json())
    assert restored == decision


def test_model_config_roundtrip() -> None:
    config = samples.make_model_config()
    assert ModelConfig.model_validate_json(config.model_dump_json()) == config


def test_price_book_roundtrip() -> None:
    book = samples.make_price_book()
    assert PriceBook.model_validate_json(book.model_dump_json()) == book


def test_audit_record_roundtrip_preserves_cost() -> None:
    record = samples.make_audit_record()
    restored = AuditRecord.model_validate_json(record.model_dump_json())
    assert restored == record
    assert restored.total_cost == record.total_cost
