"""Human review fallback: build review items and capture corrections.

When the gates and the judge cannot resolve a field, it is enqueued for a human who sees
only the field, its candidates and the page crop. The reviewer's decision and identity are
recorded in the audit trail, and :func:`collect_corrections` turns those decisions into
typed training and evaluation data.
"""

from pdf_extract_core.review.corrections import HumanCorrection, collect_corrections
from pdf_extract_core.review.fallback import build_review_item, review_item_id

__all__ = [
    "HumanCorrection",
    "build_review_item",
    "collect_corrections",
    "review_item_id",
]
