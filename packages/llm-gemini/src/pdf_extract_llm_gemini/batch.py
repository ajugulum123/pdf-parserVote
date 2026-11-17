"""Batch extraction over the Gemini Batch API.

For large, non-latency-sensitive runs, extraction requests go through the Batch API (~50%
cheaper) instead of one live call per page. Each item carries the same system instruction,
content parts and response schema the live provider sends, so results are identical.
Requests and responses are correlated by a caller-chosen key.
"""

from collections.abc import Mapping, Sequence

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import ExtractResult
from pdf_extract_core.models.config import InputMode, ModelSpec
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_llm_gemini import parsing, prompts
from pdf_extract_llm_gemini._requests import build_extract_parts
from pdf_extract_llm_gemini.provider import DEFAULT_IMAGE_MIME
from pdf_extract_llm_gemini.transport import BatchItem, GeminiTransport


class GeminiBatchExtractor:
    """Builds, submits and parses batched extraction requests for the Gemini voter."""

    def __init__(
        self,
        spec: ModelSpec,
        *,
        transport: GeminiTransport,
        blob_store: BlobStore | None = None,
        image_mime_type: str = DEFAULT_IMAGE_MIME,
    ) -> None:
        self._spec = spec
        self._transport = transport
        self._blob_store = blob_store
        self._image_mime_type = image_mime_type

    async def build_item(
        self, key: str, page: Page, schema: FieldSchema, input_mode: InputMode = "image"
    ) -> BatchItem:
        """Build one batch item for ``page`` under ``key`` (image mode by default)."""
        parts = await build_extract_parts(
            page,
            schema,
            input_mode,
            image_mime_type=self._image_mime_type,
            blob_store=self._blob_store,
        )
        return BatchItem(
            key=key,
            system_instruction=prompts.EXTRACT_SYSTEM_INSTRUCTION,
            parts=parts,
            response_schema=prompts.build_extract_schema(schema),
        )

    async def submit(self, items: Sequence[BatchItem]) -> str:
        """Submit the batch and return its job name."""
        return await self._transport.submit_batch(model=self._spec.model_name, items=items)

    async def results(
        self, job_name: str, schemas: Mapping[str, FieldSchema]
    ) -> dict[str, ExtractResult]:
        """Parse a finished batch's responses into ``ExtractResult``s keyed by item key.

        ``schemas`` maps each item key to the schema it was extracted against.
        """
        return {
            result.key: parsing.build_extract_result(
                result.text, result.usage_metadata, schemas[result.key]
            )
            for result in await self._transport.batch_results(job_name)
        }
