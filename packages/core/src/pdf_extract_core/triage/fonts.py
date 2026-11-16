"""Tier 1: whether the page's fonts can be decoded to real text.

A font that is not embedded, or is embedded without a ToUnicode map, cannot be reliably
turned into Unicode — a leading predictor of a broken text layer. ``FontInfo`` captures
the two flags the PDF library can report per font, and
``fonts_missing_tounicode_share`` is the fraction of fonts that are either not embedded or
lack a ToUnicode map.
"""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict


class FontInfo(BaseModel):
    """One font referenced by a page, with the two decodability flags."""

    model_config = ConfigDict(frozen=True)

    name: str
    embedded: bool
    has_tounicode: bool

    @property
    def decodable(self) -> bool:
        """True only when the font is embedded and carries a ToUnicode map."""
        return self.embedded and self.has_tounicode


def fonts_missing_tounicode_share(fonts: Sequence[FontInfo]) -> float:
    """Fraction of fonts that are not embedded or lack a ToUnicode map, in ``[0, 1]``.

    ``0.0`` when the page references no fonts: a page with no text fonts (e.g. a scanned
    image) is flagged by the image and character-count signals, not this one.
    """
    if not fonts:
        return 0.0
    missing = sum(1 for font in fonts if not font.decodable)
    return missing / len(fonts)
