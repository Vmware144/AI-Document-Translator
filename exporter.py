import logging
import re
from io import BytesIO
from pathlib import Path

from docx import Document

from document_structure import DocumentBlock, parse_markdown_blocks


logger = logging.getLogger(__name__)

LANGUAGE_FILE_CODES = {
    "English": "en",
    "Thai": "th",
    "Japanese": "ja",
    "Myanmar": "my",
    "Simplified Chinese": "zh-hans",
    "Korean": "ko",
    "French": "fr",
    "German": "de",
    "Spanish": "es",
}


def translated_filename(original_filename: str, target_language: str) -> str:
    """Build a safe filename such as contract_th_translated.docx."""
    stem = Path(original_filename).stem
    safe_stem = re.sub(r"[^\w-]+", "_", stem, flags=re.UNICODE).strip("_")
    safe_stem = safe_stem or "document"
    language_code = LANGUAGE_FILE_CODES.get(target_language, "translated")
    return f"{safe_stem}_{language_code}_translated.docx"


def _add_table_fallback(document: Document, rows: list[list[str]]) -> None:
    for row in rows:
        document.add_paragraph(" | ".join(row))


def create_structured_docx(
    translated_blocks: list[DocumentBlock], target_language: str
) -> bytes:
    """Create an editable DOCX using real Word headings, lists, and tables."""
    document = Document()
    document.core_properties.subject = f"Translated to {target_language}"

    for block in translated_blocks:
        block_type = block.get("type", "paragraph")
        text = block.get("text", "")

        if block_type in {"heading1", "heading2", "heading3"}:
            document.add_heading(text, level=int(block_type[-1]))
        elif block_type == "bullet":
            document.add_paragraph(text, style="List Bullet")
        elif block_type == "numbered":
            document.add_paragraph(text, style="List Number")
        elif block_type == "table":
            rows = block.get("rows", [])
            if not rows:
                continue
            column_count = len(rows[0])
            if not column_count or any(len(row) != column_count for row in rows):
                _add_table_fallback(document, rows)
                continue
            try:
                table = document.add_table(rows=len(rows), cols=column_count)
                table.style = "Table Grid"
                for row_index, row in enumerate(rows):
                    for column_index, value in enumerate(row):
                        cell = table.cell(row_index, column_index)
                        cell.text = value
                        if row_index == 0:
                            for run in cell.paragraphs[0].runs:
                                run.bold = True
            except Exception:
                logger.warning(
                    "Could not create a structured table; using paragraph fallback.",
                    exc_info=True,
                )
                _add_table_fallback(document, rows)
        else:
            document.add_paragraph(text)

    output = BytesIO()
    document.save(output)
    return output.getvalue()


def create_editable_docx(markdown_text: str, target_language: str) -> bytes:
    """Parse the editable Markdown preview and export its current structure."""
    return create_structured_docx(parse_markdown_blocks(markdown_text), target_language)
