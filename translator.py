import os
import re
from collections.abc import Callable

from google import genai
from groq import Groq


GEMINI_MODEL = "gemini-2.5-flash-lite"
GROQ_MODEL = "llama-3.3-70b-versatile"
MAX_CHUNK_CHARACTERS = 12_000
PROVIDERS = ("Gemini", "Groq")

LANGUAGES = {
    "English": "English",
    "Thai": "Thai",
    "Japanese": "Japanese",
    "Myanmar": "Myanmar (Burmese)",
    "Simplified Chinese": "Simplified Chinese",
    "Korean": "Korean",
    "French": "French",
    "German": "German",
    "Spanish": "Spanish",
}


class TranslationError(Exception):
    """A user-facing document translation failure."""


class ProviderAPIError(Exception):
    """A provider configuration or API failure that is eligible for fallback."""

    def __init__(self, provider: str, message: str):
        self.provider = provider
        super().__init__(message)


def _split_oversized_block(block: str, limit: int) -> list[str]:
    pieces: list[str] = []
    for line in block.splitlines() or [block]:
        if len(line) <= limit:
            pieces.append(line)
            continue
        sentences = re.split(r"(?<=[.!?。！？])\s+", line)
        current = ""
        for sentence in sentences:
            if len(sentence) > limit:
                if current:
                    pieces.append(current)
                    current = ""
                pieces.extend(sentence[start : start + limit] for start in range(0, len(sentence), limit))
            elif current and len(current) + 1 + len(sentence) > limit:
                pieces.append(current)
                current = sentence
            else:
                current = f"{current} {sentence}".strip()
        if current:
            pieces.append(current)
    return [piece for piece in pieces if piece.strip()]


def chunk_document(text: str, limit: int = MAX_CHUNK_CHARACTERS) -> list[str]:
    """Group Markdown blocks without exceeding a conservative request size."""
    blocks = re.split(r"\n\s*\n", text.strip())
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0

    for block in blocks:
        block = block.strip()
        if not block:
            continue
        candidates = [block] if len(block) <= limit else _split_oversized_block(block, limit)
        for candidate in candidates:
            added_length = len(candidate) + (2 if current else 0)
            if current and current_length + added_length > limit:
                chunks.append("\n\n".join(current))
                current = []
                current_length = 0
            current.append(candidate)
            current_length += len(candidate) + (2 if len(current) > 1 else 0)

    if current:
        chunks.append("\n\n".join(current))
    return chunks


def _system_prompt(source_language: str, target_language: str) -> str:
    if source_language == "Auto Detect":
        source_instruction = "Detect the source language automatically."
    else:
        source_instruction = f"The selected source language is {LANGUAGES[source_language]}."

    return f"""You are a professional multilingual document translator.

Translate the provided document to {LANGUAGES[target_language]}. {source_instruction}

Requirements:
- Preserve the original meaning.
- Do not summarize.
- Do not omit information.
- Do not add information.
- Preserve headings.
- Preserve paragraph separation.
- Preserve numbered lists.
- Preserve bullet lists.
- Preserve table content where possible.
- Preserve names accurately.
- Preserve dates accurately.
- Preserve numbers accurately.
- Preserve currencies accurately.
- Preserve technical terminology.
- Keep Markdown formatting when possible.
- Return ONLY the translated document.
- Do not explain the translation.
- Do not add introductory text.

Do not state the detected source language in the output."""


def translate_with_gemini(text: str, source_language: str, target_language: str) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ProviderAPIError("Gemini", "Gemini API key is missing.")

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=f"{_system_prompt(source_language, target_language)}\n\nDocument section:\n{text}",
        )
    except Exception as exc:
        raise ProviderAPIError("Gemini", f"Gemini API request failed: {exc}") from exc

    try:
        translated = (response.text or "").strip()
    except Exception as exc:
        raise ProviderAPIError("Gemini", f"Could not read the Gemini response: {exc}") from exc
    if not translated:
        raise ProviderAPIError("Gemini", "Gemini returned an empty response.")
    return translated


def translate_with_groq(text: str, source_language: str, target_language: str) -> str:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise ProviderAPIError("Groq", "Groq API key is missing.")

    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": _system_prompt(source_language, target_language)},
                {"role": "user", "content": text},
            ],
        )
    except Exception as exc:
        raise ProviderAPIError("Groq", f"Groq API request failed: {exc}") from exc

    try:
        translated = (completion.choices[0].message.content or "").strip()
    except (AttributeError, IndexError, TypeError) as exc:
        raise ProviderAPIError("Groq", f"Could not read the Groq response: {exc}") from exc
    if not translated:
        raise ProviderAPIError("Groq", "Groq returned an empty response.")
    return translated


def translate_text(text: str, source_language: str, target_language: str, provider: str) -> str:
    """Route one document section to the selected cloud provider."""
    if provider == "Gemini":
        return translate_with_gemini(text, source_language, target_language)
    if provider == "Groq":
        return translate_with_groq(text, source_language, target_language)
    raise ValueError(f"Unsupported provider: {provider}")


def translate_document(
    text: str,
    source_language: str,
    target_language: str,
    provider: str,
    automatic_fallback: bool = True,
    progress_callback: Callable[[int, int, str], None] | None = None,
    fallback_callback: Callable[[int, str, str], None] | None = None,
) -> str:
    if not text.strip():
        raise TranslationError("There is no document content to translate.")
    if source_language != "Auto Detect" and source_language not in LANGUAGES:
        raise TranslationError("The selected source language is not supported.")
    if target_language not in LANGUAGES:
        raise TranslationError("The selected target language is not supported.")
    if provider not in PROVIDERS:
        raise TranslationError("The selected AI provider is not supported.")

    chunks = chunk_document(text)
    if not chunks:
        raise TranslationError("There is no document content to translate.")

    backup_provider = "Groq" if provider == "Gemini" else "Gemini"
    translations: list[str] = []

    for index, chunk in enumerate(chunks, start=1):
        if progress_callback:
            progress_callback(index, len(chunks), provider)
        try:
            translated = translate_text(chunk, source_language, target_language, provider)
        except ProviderAPIError as primary_error:
            if not automatic_fallback:
                raise TranslationError(
                    f"Translation failed at section {index} of {len(chunks)}. {primary_error}"
                ) from primary_error

            if fallback_callback:
                fallback_callback(index, provider, backup_provider)
            if progress_callback:
                progress_callback(index, len(chunks), backup_provider)
            try:
                translated = translate_text(chunk, source_language, target_language, backup_provider)
            except ProviderAPIError as backup_error:
                raise TranslationError(
                    f"Both providers failed at section {index} of {len(chunks)}. "
                    f"{primary_error} {backup_error}"
                ) from backup_error

        translations.append(translated)

    return "\n\n".join(translations)
