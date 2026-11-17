"""The on-disk formats for the hand-labeled eval set and the labeled page set.

Two artifacts drive Phase 6, both plain JSON so a human can author and inspect them:

* **Eval set** (:class:`EvalSet`) — 50-100 representative documents, each with its
  ground-truth field values. Because runs use fake providers (no API keys, no live calls),
  every document also carries the **recorded voter responses** (:class:`VoterResponses`)
  that the two LLMs and the judge would return, so the pipeline replays deterministically.
  The parser vote is *not* recorded: it is produced deterministically by the real
  :class:`~pdf_extract_core.parsers.invoice.InvoiceParser` from the page text.
* **Labeled page set** (:class:`LabeledPageSet`) — a few hundred pages each marked ``clean``
  or ``messy``, used by calibration to pick triage thresholds. A page is either a reference
  into a committed fixture PDF or an inline text layer.

The field schemas live inside the eval set (one :class:`~pdf_extract_core.models.schema.
FieldSchema` per document type), so the file is self-describing.
"""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from pdf_extract_core.models.schema import FieldSchema


class PageSpec(BaseModel):
    """One page of a synthetic eval document: its text layer and render geometry.

    Enough to build a :class:`~pdf_extract_core.models.document.Page`; the pipeline triages
    it from the text layer and OCRs it (through the fake engine) when not clean.
    """

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    text_layer: str = ""
    image_key: str | None = None
    image_width: int = Field(default=1700, gt=0)
    image_height: int = Field(default=2200, gt=0)
    dpi: int = Field(default=200, gt=0)


class VoterResponses(BaseModel):
    """Recorded responses the fake providers replay for one document.

    ``llm_a`` and ``llm_b`` map each field name to the string the model returns, or ``None``
    for an explicit abstention/absent field. ``judge`` maps a field name to the value the
    judge picks when that field escalates (``None`` → the judge answers ``none``); fields the
    judge is never asked about may be omitted.
    """

    model_config = ConfigDict(frozen=True)

    llm_a: dict[str, str | None] = Field(default_factory=dict)
    llm_b: dict[str, str | None] = Field(default_factory=dict)
    judge: dict[str, str | None] = Field(default_factory=dict)


class GroundTruthDoc(BaseModel):
    """One labeled eval document: its pages, ground truth and recorded voter responses."""

    model_config = ConfigDict(frozen=True)

    doc_id: str = Field(min_length=1)
    doc_type: str = Field(min_length=1)
    client_id: str = Field(min_length=1)
    pages: tuple[PageSpec, ...]
    ground_truth: dict[str, str | None]
    voters: VoterResponses = Field(default_factory=VoterResponses)

    @model_validator(mode="after")
    def _check_pages(self) -> GroundTruthDoc:
        if not self.pages:
            raise ValueError("a document must have at least one page")
        return self


class EvalSet(BaseModel):
    """A set of schemas and the labeled documents extracted against them."""

    model_config = ConfigDict(frozen=True)

    schemas: tuple[FieldSchema, ...]
    documents: tuple[GroundTruthDoc, ...]

    @model_validator(mode="after")
    def _check_refs(self) -> EvalSet:
        by_type = {s.doc_type for s in self.schemas}
        if len(by_type) != len(self.schemas):
            raise ValueError("duplicate doc_type among schemas")
        for doc in self.documents:
            if doc.doc_type not in by_type:
                raise ValueError(f"document {doc.doc_id!r} references unknown doc_type")
        return self

    def schema_for(self, doc_type: str) -> FieldSchema:
        for schema in self.schemas:
            if schema.doc_type == doc_type:
                return schema
        raise KeyError(doc_type)


class PageLabel(StrEnum):
    """The ground-truth triage label for a page in the calibration set."""

    CLEAN = "clean"
    MESSY = "messy"


class LabeledPage(BaseModel):
    """A page with a known clean/messy label and a source for its text/structure.

    Exactly one source is given: ``pdf_fixture`` + ``page_index`` names a 0-indexed page of a
    committed fixture PDF (triaged with full structural signals), or ``text_layer`` gives the
    page text directly (triaged text-only).
    """

    model_config = ConfigDict(frozen=True)

    page_id: str = Field(min_length=1)
    label: PageLabel
    pdf_fixture: str | None = None
    page_index: int = Field(default=0, ge=0)
    text_layer: str | None = None

    @model_validator(mode="after")
    def _check_one_source(self) -> LabeledPage:
        has_pdf = self.pdf_fixture is not None
        has_text = self.text_layer is not None
        if has_pdf == has_text:
            raise ValueError("give exactly one of pdf_fixture or text_layer")
        return self


class LabeledPageSet(BaseModel):
    """A set of clean/messy-labeled pages for triage calibration."""

    model_config = ConfigDict(frozen=True)

    pages: tuple[LabeledPage, ...]

    @model_validator(mode="after")
    def _check_nonempty(self) -> LabeledPageSet:
        if not self.pages:
            raise ValueError("a labeled page set must have at least one page")
        return self


def load_eval_set(path: str | Path) -> EvalSet:
    """Load and validate an :class:`EvalSet` from a JSON file."""
    return EvalSet.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_labeled_pages(path: str | Path) -> LabeledPageSet:
    """Load and validate a :class:`LabeledPageSet` from a JSON file."""
    return LabeledPageSet.model_validate_json(Path(path).read_text(encoding="utf-8"))


def dump_json(model: BaseModel, path: str | Path) -> Path:
    """Write ``model`` to ``path`` as indented JSON and return the path."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(model.model_dump(mode="json"), indent=2, ensure_ascii=False)
    out.write_text(text + "\n", encoding="utf-8")
    return out
