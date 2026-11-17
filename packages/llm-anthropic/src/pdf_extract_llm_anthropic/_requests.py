"""Shared request-body construction for live and batch extraction.

The online :class:`~pdf_extract_llm_anthropic.provider.AnthropicLlmProvider` and the
:class:`~pdf_extract_llm_anthropic.batch.AnthropicBatchSubmitter` must send the *same*
message shape so a document extracts identically either way — and so the cacheable system
block (the prompt cache breakpoint) sits in the same place. That shared shape lives here.
"""

from anthropic.types import MessageParam

from pdf_extract_core.models.document import Page
from pdf_extract_llm_anthropic import prompts


def page_text(page: Page) -> str:
    """The text an extraction call reads: the text layer, else the OCR text."""
    return page.text_layer.strip() or (page.ocr.text if page.ocr else "")


def extract_messages(page: Page) -> list[MessageParam]:
    """The user turn (untrusted, delimited page text) plus the JSON prefill."""
    return [
        {"role": "user", "content": prompts.extract_user_text(page_text(page))},
        {"role": "assistant", "content": prompts.JSON_PREFIX},
    ]
