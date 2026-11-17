"""The Google Gemini :class:`~pdf_extract_core.adapters.llm.LlmProvider` adapter.

Gemini is the image-mode voter (``llm_b``): in image mode it reads the rendered page
image, in text mode the page's text layer. It emits structured JSON against a
``FieldSchema`` (null allowed, with a source snippet per field), reports token usage, and
as the judge role picks one supplied candidate or none — never a new value. All document
content is sent as delimited, untrusted data; the model is given no tools.
"""

from collections.abc import Mapping, Sequence

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import (
    ExtractResult,
    JudgeCandidate,
    JudgeOutput,
)
from pdf_extract_core.models.audit import ModelVersion
from pdf_extract_core.models.config import InputMode, ModelSpec
from pdf_extract_core.models.decision import GroundingResult
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_llm_gemini import parsing, prompts
from pdf_extract_llm_gemini._requests import build_extract_parts
from pdf_extract_llm_gemini.transport import (
    ContentPart,
    GeminiTransport,
    ImagePart,
    SdkTransport,
    TextPart,
)

DEFAULT_PROVIDER = "google"
DEFAULT_ROLE = "llm_b"
DEFAULT_IMAGE_MIME = "image/png"


class GeminiLlmProvider:
    """``LlmProvider`` backed by google-genai; the image-mode voter and optional judge."""

    def __init__(
        self,
        spec: ModelSpec,
        *,
        role: str = DEFAULT_ROLE,
        blob_store: BlobStore | None = None,
        transport: GeminiTransport | None = None,
        image_mime_type: str = DEFAULT_IMAGE_MIME,
        api_key: str | None = None,
        env: Mapping[str, str] | None = None,
        cached_content: str | None = None,
    ) -> None:
        """Configure the provider.

        ``spec`` carries the model name (from config / ``PDF_EXTRACT_LLM_B_MODEL``) and
        prompt version. ``blob_store`` is required only for image-mode extraction, to
        fetch ``page.image_key``. ``transport`` is injectable for tests; otherwise an
        :class:`SdkTransport` is built and the API key is read from ``GEMINI_API_KEY`` at
        client construction. ``cached_content`` is an optional context-cache handle (see
        :meth:`create_extract_cache`) sent on each call so the stable system instruction is
        served from cache rather than re-billed.
        """
        self._spec = spec
        self._role = role
        self._blob_store = blob_store
        self._image_mime_type = image_mime_type
        self._transport: GeminiTransport = transport or SdkTransport(api_key=api_key, env=env)
        self._cached_content = cached_content

    def model_version(self) -> ModelVersion:
        return ModelVersion(
            role=self._role,
            provider=self._spec.provider or DEFAULT_PROVIDER,
            model_name=self._spec.model_name,
            prompt_version=self._spec.prompt_version,
        )

    async def extract(
        self, page: Page, schema: FieldSchema, input_mode: InputMode
    ) -> ExtractResult:
        parts = await build_extract_parts(
            page,
            schema,
            input_mode,
            image_mime_type=self._image_mime_type,
            blob_store=self._blob_store,
        )
        response = await self._transport.generate(
            model=self._spec.model_name,
            system_instruction=prompts.EXTRACT_SYSTEM_INSTRUCTION,
            parts=parts,
            response_schema=prompts.build_extract_schema(schema),
            cached_content=self._cached_content,
        )
        return parsing.build_extract_result(response.text, response.usage_metadata, schema)

    async def create_extract_cache(self, schema: FieldSchema, *, ttl_seconds: int = 3600) -> str:
        """Cache the stable extraction system instruction + schema; return the handle.

        Pass the returned name as ``cached_content`` (constructor arg) so repeated
        extractions against the same schema read the instruction from cache. Also stores it
        on this provider so subsequent ``extract`` calls use it immediately.
        """
        name = await self._transport.create_cache(
            model=self._spec.model_name,
            system_instruction=prompts.EXTRACT_SYSTEM_INSTRUCTION,
            response_schema=prompts.build_extract_schema(schema),
            ttl_seconds=ttl_seconds,
        )
        self._cached_content = name
        return name

    async def judge(
        self,
        candidates: Sequence[JudgeCandidate],
        crop: bytes,
        grounding: Sequence[GroundingResult],
    ) -> JudgeOutput:
        parts: list[ContentPart] = [
            ImagePart(data=crop, mime_type=self._image_mime_type),
            TextPart(text=prompts.build_judge_prompt(candidates, grounding)),
        ]
        response = await self._transport.generate(
            model=self._spec.model_name,
            system_instruction=prompts.JUDGE_SYSTEM_INSTRUCTION,
            parts=parts,
            response_schema=prompts.build_judge_schema(candidates),
        )
        result = parsing.parse_judge(response.text, candidates)
        return JudgeOutput(result=result, usage=parsing.parse_usage(response.usage_metadata))
