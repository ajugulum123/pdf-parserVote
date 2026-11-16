"""Tier 1: character-level encoding damage.

Three deterministic rates, each per character, that catch a text layer whose glyphs did
not decode to real Unicode — the classic symptom of a PDF whose fonts lack a usable
ToUnicode map:

* ``replacement_char_rate`` — U+FFFD, the Unicode replacement character.
* ``odd_unicode_rate`` — non-whitespace control characters and Private-Use-Area code
  points, which legitimate text essentially never contains.
* ``broken_ligature_rate`` — ``(cid:N)`` glyph-id markers (emitted when extraction falls
  back to raw glyph ids) and isolated ligature presentation forms (U+FB00-U+FB06).

Each rate is normalized by character count so pages of different lengths compare directly.
"""

import re

_REPLACEMENT = "�"
_PUA_RANGES = ((0xE000, 0xF8FF), (0xF0000, 0xFFFFD), (0x100000, 0x10FFFD))
_LIGATURE_RANGE = (0xFB00, 0xFB06)
_CID_RE = re.compile(r"\(cid:\d+\)")


def _char_total(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def replacement_char_rate(text: str) -> float:
    """Share of characters that are the Unicode replacement character U+FFFD."""
    total = _char_total(text)
    if total == 0:
        return 0.0
    return text.count(_REPLACEMENT) / total


def _is_pua(code: int) -> bool:
    return any(low <= code <= high for low, high in _PUA_RANGES)


def odd_unicode_rate(text: str) -> float:
    """Share of characters that are non-whitespace controls or Private-Use-Area glyphs."""
    total = _char_total(text)
    if total == 0:
        return 0.0
    odd = 0
    for ch in text:
        if ch.isspace():
            continue
        code = ord(ch)
        if _is_pua(code) or (code < 0x20 and ch not in "\t\n\r") or code == 0x7F:
            odd += 1
    return odd / total


def broken_ligature_rate(text: str) -> float:
    """Share of characters implicated in ``(cid:N)`` markers or lone ligature forms."""
    total = _char_total(text)
    if total == 0:
        return 0.0
    cid_chars = sum(len(match) for match in _CID_RE.findall(text))
    ligatures = sum(1 for ch in text if _LIGATURE_RANGE[0] <= ord(ch) <= _LIGATURE_RANGE[1])
    return min(1.0, (cid_chars + ligatures) / total)
