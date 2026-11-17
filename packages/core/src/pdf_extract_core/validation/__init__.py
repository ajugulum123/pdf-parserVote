"""Post-voting validation rules and their application.

After the voting gate settles each field, validation rules check the document as a whole:
required fields are present, cross-field invariants hold (line items sum to the total,
dates are ordered, IDs match a format). Rules are configured per document type in a
:class:`ValidationRuleSet`. A failed rule produces a :class:`Violation` whose message is
shown to a human reviewer — the field (or the whole document) is sent to the review queue
(see :func:`apply_validation`).
"""

from pdf_extract_core.validation.apply import apply_validation
from pdf_extract_core.validation.rules import (
    DateOrder,
    Pattern,
    RequiredField,
    RuleScope,
    SumEquals,
    ValidationReport,
    ValidationRule,
    ValidationRuleSet,
    Violation,
    validate,
)

__all__ = [
    "DateOrder",
    "Pattern",
    "RequiredField",
    "RuleScope",
    "SumEquals",
    "ValidationReport",
    "ValidationRule",
    "ValidationRuleSet",
    "Violation",
    "apply_validation",
    "validate",
]
