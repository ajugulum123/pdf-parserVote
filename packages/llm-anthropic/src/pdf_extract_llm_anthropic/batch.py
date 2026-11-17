"""Batch extraction over the Anthropic Message Batches API.

For large, non-latency-sensitive runs, extraction requests are submitted as one batch
(50% cheaper) instead of one live call per page. Each request carries the *same* body the
online provider sends — including the cacheable system block — so results are identical and
prompt caching still applies across the batch. The API key is read once at construction
(or a client is injected; tests inject a fake and make no live call). No tools are ever
passed; document text stays untrusted, delimited data.
"""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from anthropic import AsyncAnthropic
from anthropic.types import Message, TextBlock
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages import MessageBatchSucceededResult
from anthropic.types.messages.batch_create_params import Request

from pdf_extract_core.adapters.llm import ExtractResult
from pdf_extract_core.models.config import ModelRole, ModelSpec
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_llm_anthropic import prompts
from pdf_extract_llm_anthropic._requests import extract_messages
from pdf_extract_llm_anthropic._usage import to_token_usage

_PROVIDER = "anthropic"
_API_KEY_ENV = "ANTHROPIC_API_KEY"
_DEFAULT_MAX_TOKENS = 1024


@dataclass(frozen=True)
class BatchResults:
    """Parsed batch outcomes keyed by the ``custom_id`` of each submitted request.

    ``extractions`` holds the succeeded results; ``errors`` maps a ``custom_id`` to the
    non-succeeded result type (``errored`` / ``canceled`` / ``expired``), never dropped
    silently.
    """

    extractions: dict[str, ExtractResult]
    errors: dict[str, str]


class AnthropicBatchSubmitter:
    """Builds, submits and parses batched extraction requests."""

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
    ) -> None:
        if not model_name:
            raise ValueError("model_name is required")
        if not prompt_version:
            raise ValueError("prompt_version is required")
        self._model_name = model_name
        self._prompt_version = prompt_version
        self._role = role
        self._max_tokens = max_tokens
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
    ) -> "AnthropicBatchSubmitter":
        if spec.provider != _PROVIDER:
            raise ValueError(f"spec.provider is {spec.provider!r}, expected {_PROVIDER!r}")
        return cls(
            model_name=spec.model_name,
            prompt_version=spec.prompt_version,
            role=role,
            api_key=api_key,
            client=client,
        )

    def extract_request(self, custom_id: str, page: Page, schema: FieldSchema) -> Request:
        """Build one batch request (text mode) for ``page`` against ``schema``."""
        params: MessageCreateParamsNonStreaming = {
            "model": self._model_name,
            "max_tokens": self._max_tokens,
            "temperature": 0.0,
            "system": prompts.extract_system(schema),
            "messages": extract_messages(page),
        }
        return {"custom_id": custom_id, "params": params}

    async def submit(self, requests: Sequence[Request]) -> str:
        """Submit a batch and return its id."""
        batch = await self._client.messages.batches.create(requests=list(requests))
        return batch.id

    async def status(self, batch_id: str) -> str:
        """Return the batch's processing status (``in_progress`` / ``canceling`` / ``ended``)."""
        batch = await self._client.messages.batches.retrieve(batch_id)
        return batch.processing_status

    async def results(
        self, batch_id: str, schemas: Mapping[str, FieldSchema]
    ) -> BatchResults:
        """Fetch and parse a finished batch's results, keyed by ``custom_id``.

        ``schemas`` maps each request's ``custom_id`` to the schema it was extracted
        against, so the reply can be parsed into typed per-field values.
        """
        extractions: dict[str, ExtractResult] = {}
        errors: dict[str, str] = {}
        decoder = await self._client.messages.batches.results(batch_id)
        async for entry in decoder:
            custom_id = entry.custom_id
            result = entry.result
            if isinstance(result, MessageBatchSucceededResult):
                schema = schemas[custom_id]
                values, snippets = prompts.parse_extract(_reply_text(result.message), schema)
                extractions[custom_id] = ExtractResult(
                    values=values, snippets=snippets, usage=to_token_usage(result.message.usage)
                )
            else:
                errors[custom_id] = result.type
        return BatchResults(extractions=extractions, errors=errors)


def _reply_text(message: Message) -> str:
    return "".join(block.text for block in message.content if isinstance(block, TextBlock))
