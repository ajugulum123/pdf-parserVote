"""Layout-aware chunking: split a document into chunks by page or section.

Fixed-size chunking cuts tables and sentences in half, so chunks follow layout instead:
the unit is a page, optionally split into sections on blank-line boundaries, with
table-like blocks kept whole (never split across chunks). Each chunk carries the page it
came from so retrieval can cite it. Chunks are embedded by the embedding adapter and
stored with the embedding model version; this module does no embedding itself.
"""

from pdf_extract_core.models.document import Document, Page
from pdf_extract_storage_supabase.models import ChunkInput


def _page_text(page: Page) -> str:
    """The best available text for a page: the text layer, else OCR text."""
    if page.text_layer.strip():
        return page.text_layer
    if page.ocr is not None:
        return page.ocr.text
    return ""


def _looks_like_table_row(line: str) -> bool:
    """A line with wide internal gaps or mostly digits reads as a table row."""
    if "  " in line.strip():  # aligned columns leave multi-space gaps
        return True
    tokens = line.split()
    if len(tokens) >= 3:
        numeric = sum(1 for t in tokens if any(ch.isdigit() for ch in t))
        if numeric >= len(tokens) - 1:
            return True
    return False


def _split_sections(text: str) -> list[str]:
    """Split ``text`` into sections on blank lines, keeping table blocks whole.

    Consecutive table-like lines are merged into a single section even when blank lines
    separate them, so a table is never cut across chunks.
    """
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.strip() == "":
            if current:
                blocks.append(current)
                current = []
            continue
        current.append(line)
    if current:
        blocks.append(current)

    merged: list[list[str]] = []
    for block in blocks:
        if merged and _is_table_block(block) and _is_table_block(merged[-1]):
            merged[-1].extend(block)
        else:
            merged.append(block)
    return ["\n".join(block).strip() for block in merged if "\n".join(block).strip()]


def _is_table_block(lines: list[str]) -> bool:
    return bool(lines) and all(_looks_like_table_row(line) for line in lines)


def chunk_document(document: Document, *, by_section: bool = True) -> tuple[ChunkInput, ...]:
    """Chunk ``document`` by layout.

    With ``by_section`` (default) each page is split into sections, tables kept whole; each
    page's chunk ids are suffixed ``:p<page>:s<index>``. Without it the whole page is one
    chunk, suffixed ``:p<page>``. Empty pages and empty sections are skipped.
    """
    chunks: list[ChunkInput] = []
    for page in document.pages:
        text = _page_text(page)
        if not text.strip():
            continue
        if by_section:
            sections = _split_sections(text)
            for index, section in enumerate(sections):
                chunks.append(
                    ChunkInput(
                        chunk_id=f"{document.document_id}:p{page.page_number}:s{index}",
                        page_number=page.page_number,
                        text=section,
                    )
                )
        else:
            chunks.append(
                ChunkInput(
                    chunk_id=f"{document.document_id}:p{page.page_number}",
                    page_number=page.page_number,
                    text=text.strip(),
                )
            )
    return tuple(chunks)
