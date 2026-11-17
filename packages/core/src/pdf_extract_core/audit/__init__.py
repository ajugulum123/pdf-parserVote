"""Querying the per-document audit trail.

One :class:`~pdf_extract_core.models.audit.AuditRecord` is stored per document; these pure
helpers make it queryable by document (the record itself), by field (its decision and the
gates that touched it) and by decision path, plus per-call cost rollups.
"""

from pdf_extract_core.audit.query import (
    decision_for_field,
    decisions_by_path,
    gate_decisions_for,
    gates_for_field,
    total_cost_by_kind,
    usages_by_kind,
)

__all__ = [
    "decision_for_field",
    "decisions_by_path",
    "gate_decisions_for",
    "gates_for_field",
    "total_cost_by_kind",
    "usages_by_kind",
]
