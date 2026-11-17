"""Shared extraction-request builders for the live provider and the batch extractor.

Both must assemble the same content parts for a page so a document extracts identically
online or in a batch. The image-mode path needs the page image bytes, fetched from the
blob store; the text-mode path reads the page's text layer.
"""

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.models.config import InputMode
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_llm_gemini import prompts
from pdf_extract_llm_gemini.transport import ContentPart, ImagePart, TextPart


async def build_extract_parts(
    page: Page,
    schema: FieldSchema,
    input_mode: InputMode,
    *,
    image_mime_type: str,
    blob_store: BlobStore | None,
) -> list[ContentPart]:
    """Build the content parts for one page extraction in the given input mode."""
    if input_mode == "image":
        image = await _load_page_image(page, blob_store)
        return [
            ImagePart(data=image, mime_type=image_mime_type),
            TextPart(text=prompts.build_extract_image_prompt(schema)),
        ]
    return [TextPart(text=prompts.build_extract_text_prompt(schema, page.text_layer))]


async def _load_page_image(page: Page, blob_store: BlobStore | None) -> bytes:
    if page.image_key is None:
        raise ValueError("image-mode extraction requires page.image_key")
    if blob_store is None:
        raise ValueError("image-mode extraction requires a blob_store to fetch the page image")
    return await blob_store.get(page.image_key)
