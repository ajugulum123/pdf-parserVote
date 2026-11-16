"""Tests for the Tier 1 dictionary-word-share check."""

from pdf_extract_core.triage.dictionary import (
    dict_word_share,
    is_structural,
    is_valid_word,
    tokenize,
)
from pdf_extract_core.triage.words import COMMON_WORDS


def test_tokenize_splits_on_non_word_chars() -> None:
    # Hyphens and apostrophes stay inside a token; other punctuation (commas, periods,
    # colons, currency symbols) splits — so a separated number yields numeric sub-tokens,
    # each of which is still structural-valid.
    assert tokenize("Invoice INV-42: total $1,250.00") == [
        "Invoice",
        "INV-42",
        "total",
        "1",
        "250",
        "00",
    ]
    assert tokenize("client's year-end report") == ["client's", "year-end", "report"]
    assert tokenize("") == []


def test_structural_tokens() -> None:
    assert is_structural("1250")
    assert is_structural("$1,250.00")
    assert is_structural("2026-01-15")
    assert is_structural("INV-42")  # all-caps id with a digit
    assert not is_structural("invoice")  # a plain word is not structural
    assert not is_structural("ABC")  # all-caps but no digit -> not an id


def test_is_valid_word_uses_vocabulary() -> None:
    vocab = frozenset({"consulting"})
    assert is_valid_word("consulting", vocab)
    assert is_valid_word("CONSULTING", vocab)  # case-folded
    assert not is_valid_word("qwxz", vocab)
    assert is_valid_word("2026", vocab)  # structural even if not in vocab


def test_clean_text_has_high_share() -> None:
    text = "Invoice number INV-42 total amount due is 1250.00 net 30 days"
    assert dict_word_share(text) > 0.9


def test_gibberish_has_low_share() -> None:
    text = "xqzt wdfgh rrkln zxcvbn qwrtp lkjhgf mnbvcx"
    assert dict_word_share(text) < 0.1


def test_empty_text_is_neutral() -> None:
    # No tokens -> 1.0, so a blank page is flagged by char-count, not this signal.
    assert dict_word_share("") == 1.0
    assert dict_word_share("   \n ") == 1.0


def test_domain_vocabulary_extends_defaults() -> None:
    text = "widget flux capacitor"
    base = dict_word_share(text)
    extended = dict_word_share(text, vocabulary=COMMON_WORDS | {"widget", "flux", "capacitor"})
    assert extended > base
    assert extended == 1.0
