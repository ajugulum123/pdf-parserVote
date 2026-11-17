"""The deterministic-parser framework.

A :class:`FieldParser` is a per-document-type deterministic voter: given a document and
its schema it returns raw values only for the fields it can confidently extract. A parser
**abstains** — it simply omits a field — when it finds nothing or when the value fails the
field's validation; it never votes "no". Parsing is pure CPU work on already-loaded text,
so it is synchronous (no I/O). :func:`validate_value` is the shared gate a parser uses to
decide whether an extracted value is well-formed enough to vote.
"""

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Protocol, runtime_checkable

from pdf_extract_core.models.document import Document
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType
from pdf_extract_core.normalize import _DATE_FORMATS, _NON_NUMERIC


@runtime_checkable
class DocumentParser(Protocol):
    """Anything that deterministically extracts raw field values from a document.

    Both a single :class:`FieldParser` and a :class:`ParserRegistry` satisfy this, so the
    pipeline accepts either as its parser voter.
    """

    def parse(self, document: Document, schema: FieldSchema) -> dict[str, str]:
        """Return ``{field_name: raw_value}`` for confidently extracted fields only."""
        ...


@runtime_checkable
class FieldParser(Protocol):
    """Deterministic extraction for one document type."""

    @property
    def doc_type(self) -> str:
        """The schema ``doc_type`` this parser handles."""
        ...

    def parse(self, document: Document, schema: FieldSchema) -> dict[str, str]:
        """Return ``{field_name: raw_value}`` for confidently extracted fields only."""
        ...


class ParserRegistry:
    """Maps a document type to the parser that handles it."""

    def __init__(self) -> None:
        self._by_type: dict[str, FieldParser] = {}

    def register(self, parser: FieldParser) -> None:
        self._by_type[parser.doc_type] = parser

    def get(self, doc_type: str) -> FieldParser | None:
        return self._by_type.get(doc_type)

    def parse(self, document: Document, schema: FieldSchema) -> dict[str, str]:
        """Parse with the registered parser for ``schema.doc_type``; ``{}`` if none."""
        parser = self.get(schema.doc_type)
        if parser is None:
            return {}
        return parser.parse(document, schema)


def validate_value(raw: str, spec: FieldSpec) -> bool:
    """Return whether ``raw`` is a well-formed value for ``spec``'s type.

    A parser calls this before emitting a value so it abstains on malformed extractions.
    """
    value = raw.strip()
    if not value:
        return False
    match spec.type:
        case FieldType.STRING:
            return True
        case FieldType.BOOLEAN:
            return value.casefold() in {"true", "false", "yes", "no", "y", "n", "0", "1"}
        case FieldType.INTEGER:
            return _is_integer(value)
        case FieldType.NUMBER | FieldType.CURRENCY:
            return _is_number(value)
        case FieldType.DATE:
            return _is_date(value)


def _is_number(value: str) -> bool:
    stripped = _NON_NUMERIC.sub("", value).replace(",", "")
    if not stripped or stripped in {"-", ".", "-."}:
        return False
    try:
        Decimal(stripped)
    except InvalidOperation:
        return False
    return True


def _is_integer(value: str) -> bool:
    stripped = _NON_NUMERIC.sub("", value).replace(",", "")
    if not stripped or "." in stripped:
        return False
    try:
        int(stripped)
    except ValueError:
        return False
    return True


def _is_date(value: str) -> bool:
    for fmt in _DATE_FORMATS:
        try:
            datetime.strptime(value, fmt)
        except ValueError:
            continue
        return True
    return False
