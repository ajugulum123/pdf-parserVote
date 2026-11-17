"""Chat-completions request-body construction for extraction and judging.

Builds the JSON body posted to ``<base_url>/chat/completions`` in the OpenAI-compatible
shape that vLLM, Ollama and LM Studio all accept: a ``messages`` list, ``temperature`` 0
for determinism, and ``response_format={"type": "json_object"}`` so the reply is a JSON
object. Image content (image-mode extraction, and the judge crop) is sent inline as a
base64 ``data:`` URI in an ``image_url`` content part. No tools are ever included.
"""

import base64
from collections.abc import Sequence
from typing import Any

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.models.config import InputMode
from pdf_extract_core.models.decision import GroundingResult
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_llm_openai_compatible import prompts

_JSON_RESPONSE_FORMAT = {"type": "json_object"}


def page_text(page: Page) -> str:
    """The text an extraction call reads: the text layer, else the OCR text."""
    return page.text_layer.strip() or (page.ocr.text if page.ocr else "")


def _data_uri(data: bytes, mime_type: str) -> str:
    return f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"


def _image_content_part(data: bytes, mime_type: str) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": _data_uri(data, mime_type)}}


async def build_extract_body(
    *,
    model_name: str,
    page: Page,
    schema: FieldSchema,
    input_mode: InputMode,
    max_tokens: int,
    image_mime_type: str,
    blob_store: BlobStore | None,
) -> dict[str, Any]:
    """Build the chat-completions body for an extraction call.

    Text mode sends the delimited page text. Image mode fetches ``page.image_key`` via
    the injected :class:`BlobStore` and sends the rendered page image alongside a short
    instruction; it requires both a key and a blob store.
    """
    user_content: list[dict[str, Any]]
    if input_mode == "image":
        if blob_store is None:
            raise ValueError("image-mode extraction requires a blob_store to fetch the page image")
        if not page.image_key:
            raise ValueError("image-mode extraction requires page.image_key")
        image_bytes = await blob_store.get(page.image_key)
        user_content = [
            {"type": "text", "text": "Extract the schema fields from this page image."},
            _image_content_part(image_bytes, image_mime_type),
        ]
    else:
        user_content = [{"type": "text", "text": prompts.extract_user_text(page_text(page))}]

    return {
        "model": model_name,
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "response_format": _JSON_RESPONSE_FORMAT,
        "messages": [
            {"role": "system", "content": prompts.extract_system(schema)},
            {"role": "user", "content": user_content},
        ],
    }


def build_judge_body(
    *,
    model_name: str,
    candidates: Sequence[JudgeCandidate],
    crop: bytes,
    grounding: Sequence[GroundingResult],
    max_tokens: int,
    image_mime_type: str,
) -> dict[str, Any]:
    """Build the chat-completions body for a judge call (crop image + candidates)."""
    user_content: list[dict[str, Any]] = [
        {"type": "text", "text": prompts.judge_user_text(candidates, grounding)},
        _image_content_part(crop, image_mime_type),
    ]
    return {
        "model": model_name,
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "response_format": _JSON_RESPONSE_FORMAT,
        "messages": [
            {"role": "system", "content": prompts.judge_system()},
            {"role": "user", "content": user_content},
        ],
    }
