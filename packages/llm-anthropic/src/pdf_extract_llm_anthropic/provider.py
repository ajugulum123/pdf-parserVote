"""``AnthropicLlmProvider`` — an :class:`LlmProvider` backed by the Anthropic SDK.

The same class serves a voter role (``llm_a``, reading the page text layer) and the
judge role (Claude Opus), since both are the same vendor behind the same Protocol. It
imports the ``anthropic`` SDK; the core never does. No tools are ever passed, so the
model can only return values. The API key is read from ``ANTHROPIC_API_KEY`` once, at
client construction; a client may be injected instead (tests do this — no live calls).
"""

import base64
import os
from collections.abc import Sequence
from typing import Literal

from anthropic import AsyncAnthropic
from anthropic.types import (
    Base64ImageSourceParam,
    ImageBlockParam,
    Message,
    MessageParam,
    TextBlock,
    TextBlockParam,
)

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
from pdf_extract_llm_anthropic import prompts
from pdf_extract_llm_anthropic._usage import to_token_usage

_PROVIDER = "anthropic"
_API_KEY_ENV = "ANTHROPIC_API_KEY"

ImageMediaType = Literal["image/jpeg", "image/png", "image/gif", "image/webp"]

# Extraction replies are short JSON objects; judging shorter still.
_DEFAULT_MAX_TOKENS = 1024


class AnthropicLlmProvider:
    """Structured extraction and constrained judging over the Anthropic Messages API."""

    def __init__(
        self,
        *,
        model_name: str,
        prompt_version: str,
        role: str = ModelRole.LLM_A.value,
        api_key: str | None = None,
        client: AsyncAnthropic | None = None,
        max_tokens: int = _DEFAULT_MAX_TOKENS,
        timeout: float = 60.0,
        crop_media_type: ImageMediaType = "image/png",
    ) -> None:
        if not model_name:
            raise ValueError("model_name is required")
        if not prompt_version:
            raise ValueError("prompt_version is required")
        self._model_name = model_name
        self._prompt_version = prompt_version
        self._role = role
        self._max_tokens = max_tokens
        self._crop_media_type: ImageMediaType = crop_media_type
        if client is not None:
            self._client = client
        else:
            key = api_key if api_key is not None else os.environ.get(_API_KEY_ENV)
            if not key:
                raise ValueError(f"{_API_KEY_ENV} is not set; provide api_key or inject a client")
            self._client = AsyncAnthropic(api_key=key, timeout=timeout)

    @classmethod
    def from_spec(
        cls,
        spec: ModelSpec,
        *,
        role: str = ModelRole.LLM_A.value,
        api_key: str | None = None,
        client: AsyncAnthropic | None = None,
    ) -> "AnthropicLlmProvider":
        """Build a provider from a core :class:`ModelSpec` (provider/model/prompt)."""
        if spec.provider != _PROVIDER:
            raise ValueError(f"spec.provider is {spec.provider!r}, expected {_PROVIDER!r}")
        return cls(
            model_name=spec.model_name,
            prompt_version=spec.prompt_version,
            role=role,
            api_key=api_key,
            client=client,
        )

    def model_version(self) -> ModelVersion:
        return ModelVersion(
            role=self._role,
            provider=_PROVIDER,
            model_name=self._model_name,
            prompt_version=self._prompt_version,
        )

    async def extract(
        self, page: Page, schema: FieldSchema, input_mode: InputMode
    ) -> ExtractResult:
        if input_mode != "text":
            raise ValueError(
                "AnthropicLlmProvider is the text voter; a Page carries no image bytes "
                "to this interface, so input_mode='image' is unsupported here"
            )
        page_text = page.text_layer.strip() or (page.ocr.text if page.ocr else "")
        messages: list[MessageParam] = [
            {"role": "user", "content": prompts.extract_user_text(page_text)},
            {"role": "assistant", "content": prompts.JSON_PREFIX},
        ]
        message = await self._client.messages.create(
            model=self._model_name,
            max_tokens=self._max_tokens,
            temperature=0.0,
            system=prompts.extract_system(schema),
            messages=messages,
        )
        values, snippets = prompts.parse_extract(_reply_text(message), schema)
        return ExtractResult(values=values, snippets=snippets, usage=_usage(message))

    async def judge(
        self,
        candidates: Sequence[JudgeCandidate],
        crop: bytes,
        grounding: Sequence[GroundingResult],
    ) -> JudgeOutput:
        text_block: TextBlockParam = {
            "type": "text",
            "text": prompts.judge_user_text(candidates, grounding),
        }
        image_block: ImageBlockParam = {
            "type": "image",
            "source": Base64ImageSourceParam(
                type="base64",
                media_type=self._crop_media_type,
                data=base64.b64encode(crop).decode("ascii"),
            ),
        }
        messages: list[MessageParam] = [
            {"role": "user", "content": [text_block, image_block]},
            {"role": "assistant", "content": prompts.JSON_PREFIX},
        ]
        message = await self._client.messages.create(
            model=self._model_name,
            max_tokens=self._max_tokens,
            temperature=0.0,
            system=prompts.judge_system(),
            messages=messages,
        )
        candidate_id, snippet, reason = prompts.parse_judge_choice(_reply_text(message))
        result = _resolve_choice(candidate_id, snippet, reason, candidates, grounding)
        return JudgeOutput(result=result, usage=_usage(message))


def _reply_text(message: Message) -> str:
    return "".join(block.text for block in message.content if isinstance(block, TextBlock))


def _usage(message: Message) -> TokenUsage:
    return to_token_usage(message.usage)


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
_: type[LlmProvider] = AnthropicLlmProvider
