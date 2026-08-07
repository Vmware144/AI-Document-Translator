import tempfile
from pathlib import Path

from docling.datamodel.settings import settings as docling_settings

# TorchInductor requires a native C++ compiler on Windows. Model compilation is
# only a performance optimization, so keep Docling inference portable.
docling_settings.inference.compile_torch_models = False

from docling.document_converter import DocumentConverter


class DocumentExtractionError(Exception):
    """A user-facing document extraction failure."""


def extract_document(file_bytes: bytes, suffix: str) -> str:
    """Extract Markdown with Docling and always remove the temporary upload."""
    if suffix not in {".pdf", ".docx"}:
        raise DocumentExtractionError("Only PDF and DOCX documents are supported.")
    if not file_bytes:
        raise DocumentExtractionError("The uploaded document is empty.")

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temporary_file:
            temporary_file.write(file_bytes)
            temporary_path = Path(temporary_file.name)

        result = DocumentConverter().convert(str(temporary_path))
        content = result.document.export_to_markdown().strip()
        if not content:
            raise DocumentExtractionError("No text could be extracted from this document.")
        return content
    except DocumentExtractionError:
        raise
    except Exception as exc:
        if "libgl.so.1" in str(exc).lower():
            raise DocumentExtractionError(
                "Document processing service is missing a required system library. "
                "Please check the Streamlit deployment dependencies."
            ) from exc
        raise DocumentExtractionError(
            "Could not extract this document. The file may be corrupted or unsupported."
        ) from exc
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
