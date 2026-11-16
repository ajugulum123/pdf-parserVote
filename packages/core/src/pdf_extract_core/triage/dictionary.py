"""Tier 1: the share of tokens that look like real words.

A healthy text layer is mostly dictionary words, numbers, dates and identifiers. A broken
one is mostly glyph soup — ``(cid:12)`` markers, mojibake, replacement characters — so a
low valid-token share is a strong "messy" signal.

Validity is deterministic and dependency-free: a token counts as valid when it is
*structural* (a number, money amount, date-like or an all-caps identifier) or an
alphabetic word in a vocabulary. The vocabulary is a small bundled set of common English
words unioned with a caller-supplied domain vocabulary. Coverage need not be exhaustive —
this is one signal in a weighted sum, and under-counting only biases toward ``messy``,
which is the safe direction.
"""

import re

from pdf_extract_core.triage.words import COMMON_WORDS

_TOKEN_RE = re.compile(r"[^\W_]+(?:['\u2019-][^\W_]+)*", re.UNICODE)
_NUMERIC_RE = re.compile(r"^[-+]?\$?€?£?\d[\d,.\s]*%?$")
_DATE_RE = re.compile(r"^\d{1,4}[-/.]\d{1,2}([-/.]\d{1,4})?$")
_ID_RE = re.compile(r"^[A-Z0-9]{2,}(?:[-/][A-Z0-9]+)*$")


def tokenize(text: str) -> list[str]:
    """Split ``text`` into word-like tokens (letters/digits, keeping ``'`` and ``-``)."""
    return _TOKEN_RE.findall(text)


def is_structural(token: str) -> bool:
    """A number, money amount, date-like value or an all-caps alphanumeric identifier."""
    if _NUMERIC_RE.match(token) or _DATE_RE.match(token):
        return True
    return bool(_ID_RE.match(token) and any(ch.isdigit() for ch in token))


def is_valid_word(token: str, vocabulary: frozenset[str]) -> bool:
    """True when ``token`` is structural or an alphabetic word in ``vocabulary``."""
    if is_structural(token):
        return True
    lowered = token.casefold()
    return lowered.isalpha() and lowered in vocabulary


def dict_word_share(text: str, *, vocabulary: frozenset[str] = COMMON_WORDS) -> float:
    """Fraction of tokens that are valid words, in ``[0, 1]``.

    Returns ``1.0`` for text with no tokens: emptiness is captured by the character-count
    signal, so this check stays neutral rather than falsely flagging a blank page.
    """
    tokens = tokenize(text)
    if not tokens:
        return 1.0
    valid = sum(1 for token in tokens if is_valid_word(token, vocabulary))
    return valid / len(tokens)
