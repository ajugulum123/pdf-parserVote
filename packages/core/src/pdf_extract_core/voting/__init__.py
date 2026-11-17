"""The voting gate: the pure decision table, its glue, policy and metrics."""

from pdf_extract_core.voting.gate import FieldVotes, GatedField, gate_field
from pdf_extract_core.voting.metrics import (
    is_parser_outvoted,
    parser_outvoted_rate,
    parser_outvoted_rate_by_doc_type,
)
from pdf_extract_core.voting.policy import VotingPolicy
from pdf_extract_core.voting.table import VotingAction, VotingDecision, decide_field

__all__ = [
    "FieldVotes",
    "GatedField",
    "VotingAction",
    "VotingDecision",
    "VotingPolicy",
    "decide_field",
    "gate_field",
    "is_parser_outvoted",
    "parser_outvoted_rate",
    "parser_outvoted_rate_by_doc_type",
]
