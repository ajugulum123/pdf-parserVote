"""``OpenAICompatibleLlmProvider`` — an :class:`LlmProvider` over any OpenAI-compatible
``/v1/chat/completions`` endpoint (vLLM, Ollama, LM Studio, …).

This is the self-hosted / hybrid deployment path from Phase 9: open-weight models served
behind the OpenAI chat-completions API can act as either voter (``llm_a`` text or
``llm_b`` image) or the judge, so documents never leave a team's network. The adapter
speaks plain HTTP over an injected :class:`httpx.AsyncClient`, so tests drive it with a
mock transport and make no live calls. No tools are ever sent — the model only returns
values. The API key (optional for local servers) is read from the environment and sent
only as a Bearer header, never logged.
"""

from collections.abc import Sequence
from typing import Any

import httpx

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import (
    ExtractResult,
    JudgeCandidate,
    JudgeOutput,
    LlmProvider,
    TokenUsage,
)
from pdf_extract_core.models.audit import ModelVersion
from pdf_extract_core.models.config import InputMode, ModelRole, ModelSpec
from pdf_extract_core.models.decision import GroundingResult, JudgeResult
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_llm_openai_compatible import prompts
from pdf_extract_llm_openai_compatible._payloads import build_extract_body, build_judge_body
from pdf_extract_llm_openai_compatible._usage import to_token_usage
from pdf_extract_llm_openai_compatible.env import (
    _PROVIDER,
    EndpointConfig,
    load_endpoint_config,
)

_COMPLETIONS_PATH = "/chat/completions"
_DEFAULT_IMAGE_MIME = "image/png"

# Extraction replies are short JSON objects; judging shorter still.
_DEFAULT_MAX_TOKENS = 1024


class OpenAICompatibleLlmProvider:
    """Structured extraction and constrained judging over a chat-completions endpoint."""

    def __init__(
        self,
        *,
        model_name: str,
        prompt_version: str,
        role: str = ModelRole.LLM_A.value,
        config: EndpointConfig | None = None,
        client: httpx.AsyncClient | None = None,
        blob_store: BlobStore | None = None,
        max_tokens: int = _DEFAULT_MAX_TOKENS,
        timeout: float = 120.0,
        image_mime_type: str = _DEFAULT_IMAGE_MIME,
    ) -> None:
        if not model_name:
            raise ValueError("model_name is required")
        if not prompt_version:
            raise ValueError("prompt_version is required")
        self._model_name = model_name
        self._prompt_version = prompt_version
        self._role = role
        self._blob_store = blob_store
        self._max_tokens = max_tokens
        self._image_mime_type = image_mime_type
        self._config = config if config is not None else load_endpoint_config()
        if client is not None:
            self._client = client
        else:
            self._client = httpx.AsyncClient(base_url=self._config.base_url, timeout=timeout)

    @classmethod
    def from_spec(
        cls,
        spec: ModelSpec,
        *,
        role: str = ModelRole.LLM_A.value,
        config: EndpointConfig | None = None,
        client: httpx.AsyncClient | None = None,
        blob_store: BlobStore | None = None,
    ) -> "OpenAICompatibleLlmProvider":
        """Build a provider from a core :class:`ModelSpec` (provider/model/prompt)."""
        if spec.provider != _PROVIDER:
            raise ValueError(f"spec.provider is {spec.provider!r}, expected {_PROVIDER!r}")
        return cls(
            model_name=spec.model_name,
            prompt_version=spec.prompt_version,
            role=role,
            config=config,
            client=client,
            blob_store=blob_store,
        )

    def model_version(self) -> ModelVersion:
        return ModelVersion(
            role=self._role,
            provider=_PROVIDER,
            model_name=self._model_name,
            prompt_version=self._prompt_version,
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._config.api_key:
            headers["Authorization"] = f"Bearer {self._config.api_key}"
        return headers

    async def _complete(self, body: dict[str, Any]) -> tuple[str, TokenUsage]:
        """POST a chat-completions request and return the reply text and token usage."""
        response = await self._client.post(_COMPLETIONS_PATH, json=body, headers=self._headers())
        response.raise_for_status()
        payload = response.json()
        return _reply_text(payload), to_token_usage(payload.get("usage"))

    async def extract(
        self, page: Page, schema: FieldSchema, input_mode: InputMode
    ) -> ExtractResult:
        body = await build_extract_body(
            model_name=self._model_name,
            page=page,
            schema=schema,
            input_mode=input_mode,
            max_tokens=self._max_tokens,
            image_mime_type=self._image_mime_type,
            blob_store=self._blob_store,
        )
        text, usage = await self._complete(body)
        values, snippets = prompts.parse_extract(text, schema)
        return ExtractResult(values=values, snippets=snippets, usage=usage)

    async def judge(
        self,
        candidates: Sequence[JudgeCandidate],
        crop: bytes,
        grounding: Sequence[GroundingResult],
    ) -> JudgeOutput:
        body = build_judge_body(
            model_name=self._model_name,
            candidates=candidates,
            crop=crop,
            grounding=grounding,
            max_tokens=self._max_tokens,
            image_mime_type=self._image_mime_type,
        )
        text, usage = await self._complete(body)
        candidate_id, snippet, reason = prompts.parse_judge_choice(text)
        result = _resolve_choice(candidate_id, snippet, reason, candidates, grounding)
        return JudgeOutput(result=result, usage=usage)


def _reply_text(payload: object) -> str:
    """Extract ``choices[0].message.content`` from a chat-completions response.

    Returns an empty string when the shape is unexpected; downstream parsing then treats
    the reply as malformed (an extraction of all-null values, or a judge ``none``).
    """
    if not isinstance(payload, dict):
        return ""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    return content if isinstance(content, str) else ""


def _resolve_choice(
    candidate_id: str | None,
    snippet: str | None,
    reason: str,
    candidates: Sequence[JudgeCandidate],
    grounding: Sequence[GroundingResult],
) -> JudgeResult:
    """Turn a parsed judge id into a constrained :class:`JudgeResult`.

    The chosen value must be one of the given candidates; anything else (a null choice,
    an unknown id) collapses to ``none``. The judge never emits a new value. Location
    metadata is carried from the chosen candidate's grounding, not from the model.
    """
    if candidate_id is None:
        return JudgeResult(chosen_value=None, reason=reason or "judge chose none")
    for i, cand in enumerate(candidates):
        if cand.candidate_id == candidate_id:
            ground = grounding[i] if i < len(grounding) else None
            return JudgeResult(
                chosen_value=cand.value,
                snippet=snippet or (ground.snippet if ground else None),
                page_number=ground.page_number if ground else None,
                bbox=ground.bbox if ground else None,
                reason=reason,
            )
    return JudgeResult(chosen_value=None, reason="judge chose an unknown candidate id")


# Structural conformance to the core Protocol, checked at import time.
_: type[LlmProvider] = OpenAICompatibleLlmProvider
