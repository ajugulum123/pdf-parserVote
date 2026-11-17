"""Build the human-review item for an escalated field.

When the judge cannot resolve a field, it goes to a human — but the reviewer sees only the
field, its candidate values and the page crop, never the whole document. :func:`build_review_item`
packages exactly that context into a :class:`~pdf_extract_core.adapters.review.ReviewItem`,
keeping the candidate order as presented and deriving a stable ``item_id`` so a re-run resolves
to the same queued item.
"""

from collections.abc import Sequence

from pdf_extract_core.adapters.review import ReviewItem


def review_item_id(document_id: str, field_name: str) -> str:
    """The stable id for the review of ``field_name`` in ``document_id``."""
    return f"{document_id}:{field_name}"


def build_review_item(
    *,
    document_id: str,
    field_name: str,
    candidates: Sequence[str],
    crop_key: str | None,
    page_number: int | None,
) -> ReviewItem:
    """Package just the field, candidates and page crop for a human reviewer."""
    return ReviewItem(
        item_id=review_item_id(document_id, field_name),
        document_id=document_id,
        field_name=field_name,
        candidates=tuple(candidates),
        crop_key=crop_key,
        page_number=page_number,
    )
