"""Pure parsers turning Gemini JSON text and usage metadata into core result types.

Defensive by design: the model's structured output is untrusted and may drift, so a
missing or malformed field degrades to ``None`` (extraction) or ``none`` (judge) rather
than raising. No SDK import here.
"""

import json
from collections.abc import Sequence
from typing import Any

from pdf_extract_core.adapters.llm import ExtractResult, JudgeCandidate, TokenUsage
from pdf_extract_core.models.decision import JudgeResult
from pdf_extract_core.models.schema import FieldSchema


def _loads_object(text: str | None) -> dict[str, Any]:
    """Parse ``text`` as a JSON object, returning ``{}`` on anything unexpected."""
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _coerce_value(raw: object) -> str | None:
    """Coerce a model-supplied value to ``str`` or ``None`` (numbers/bools -> text)."""
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw
    if isinstance(raw, bool):
        return "true" if raw else "false"
    if isinstance(raw, (int, float)):
        return str(raw)
    return None


def parse_extract(
    text: str | None, schema: FieldSchema
) -> tuple[dict[str, str | None], dict[str, str]]:
    """Parse an extraction response into ``(values, snippets)`` covering every field.

    Every schema field is present in ``values`` (value or ``None``); ``snippets`` holds
    only the non-empty supporting snippets.
    """
    obj = _loads_object(text)
    values: dict[str, str | None] = {}
    snippets: dict[str, str] = {}
    for name in schema.field_names:
        field = obj.get(name)
        if isinstance(field, dict):
            values[name] = _coerce_value(field.get("value"))
            snippet = field.get("snippet")
            if isinstance(snippet, str) and snippet:
                snippets[name] = snippet
        else:
            values[name] = None
    return values, snippets


def parse_judge(text: str | None, candidates: Sequence[JudgeCandidate]) -> JudgeResult:
    """Parse a judge response, mapping ``chosen_id`` back to that candidate's value.

    An absent, null or unknown id yields a ``none`` result, so the judge can never
    introduce a value that was not among the candidates.
    """
    obj = _loads_object(text)
    by_id = {c.candidate_id: c.value for c in candidates}
    chosen_id = obj.get("chosen_id")
    reason = obj.get("reason")
    reason_text = reason if isinstance(reason, str) else ""
    if isinstance(chosen_id, str) and chosen_id in by_id:
        snippet = obj.get("snippet")
        return JudgeResult(
            chosen_value=by_id[chosen_id],
            snippet=snippet if isinstance(snippet, str) and snippet else None,
            reason=reason_text,
        )
    return JudgeResult(chosen_value=None, reason=reason_text or "no candidate chosen")


def _token_count(metadata: object, attr: str) -> int:
    value = getattr(metadata, attr, None)
    return value if isinstance(value, int) and value >= 0 else 0


def parse_usage(metadata: object) -> TokenUsage:
    """Map a response's ``usage_metadata`` to :class:`TokenUsage` (missing -> 0)."""
    return TokenUsage(
        input_tokens=_token_count(metadata, "prompt_token_count"),
        output_tokens=_token_count(metadata, "candidates_token_count"),
        cached_tokens=_token_count(metadata, "cached_content_token_count"),
    )


def build_extract_result(text: str | None, metadata: object, schema: FieldSchema) -> ExtractResult:
    """Assemble a full :class:`ExtractResult` from response text and usage metadata."""
    values, snippets = parse_extract(text, schema)
    return ExtractResult(values=values, snippets=snippets, usage=parse_usage(metadata))
