"""Building the human-review item: only field, candidates and crop; stable id."""

from pdf_extract_core.review.fallback import build_review_item, review_item_id


def test_item_id_is_stable_per_document_field() -> None:
    assert review_item_id("sha256:abc", "total") == "sha256:abc:total"


def test_build_review_item_carries_only_the_essentials() -> None:
    item = build_review_item(
        document_id="sha256:abc",
        field_name="total",
        candidates=["$1,250.00", "$1,299.00"],
        crop_key="docs/x/page-1.png",
        page_number=1,
    )
    assert item.item_id == "sha256:abc:total"
    assert item.field_name == "total"
    assert item.candidates == ("$1,250.00", "$1,299.00")
    assert item.crop_key == "docs/x/page-1.png"
    assert item.page_number == 1
    # The item exposes no document-wide content beyond these fields.
    assert set(item.model_dump()) == {
        "item_id",
        "document_id",
        "field_name",
        "candidates",
        "crop_key",
        "page_number",
    }
