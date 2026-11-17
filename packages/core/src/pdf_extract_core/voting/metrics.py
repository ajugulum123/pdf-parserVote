"""The "parser X, both LLMs Y" signal and its per-document-type rate.

When the deterministic parser produces one value and both LLMs agree on a *different*
value, that usually means the parser read a bad text layer — the page should have been
routed to OCR earlier. Tracking this rate per document type surfaces those document types.
These helpers are pure functions over stored votes, so they run over any collection of
decisions (one document, or a whole evaluation set) without touching I/O.
"""

from collections.abc import Iterable, Mapping, Sequence

from pdf_extract_core.models.vote import Vote, VoteSource


def is_parser_outvoted(votes: Sequence[Vote]) -> bool:
    """True when the parser voted a value and both LLMs agree on a different one."""
    by_source = {v.source: v for v in votes}
    parser = by_source.get(VoteSource.PARSER)
    a = by_source.get(VoteSource.LLM_A)
    b = by_source.get(VoteSource.LLM_B)
    if parser is None or a is None or b is None:
        return False
    if parser.normalized_value is None or a.normalized_value is None:
        return False
    return (
        a.normalized_value == b.normalized_value and a.normalized_value != parser.normalized_value
    )


def parser_outvoted_rate(decisions: Iterable[Sequence[Vote]]) -> float:
    """Fraction of fields where the parser was outvoted by both LLMs (0.0 if none)."""
    total = 0
    outvoted = 0
    for votes in decisions:
        total += 1
        if is_parser_outvoted(votes):
            outvoted += 1
    return outvoted / total if total else 0.0


def parser_outvoted_rate_by_doc_type(
    decisions_by_doc_type: Mapping[str, Iterable[Sequence[Vote]]],
) -> dict[str, float]:
    """Compute :func:`parser_outvoted_rate` for each document type."""
    return {
        doc_type: parser_outvoted_rate(decisions)
        for doc_type, decisions in decisions_by_doc_type.items()
    }
