import os
import re
import uuid
from collections.abc import Callable

import requests
import streamlit as st
from google import genai
from groq import Groq

from document_structure import DocumentBlock, blocks_to_markdown, parse_markdown_blocks


GEMINI_MODEL = "gemini-2.5-flash-lite"
GROQ_MODEL = "llama-3.3-70b-versatile"
AZURE_TRANSLATOR_DEFAULT_ENDPOINT = "https://api.cognitive.microsofttranslator.com"
MAX_CHUNK_CHARACTERS = 8_000
PROVIDERS = ("Azure Translator", "Gemini", "Groq")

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

AZURE_LANGUAGE_CODES = {
    "English": "en",
    "Thai": "th",
    "Japanese": "ja",
    "Myanmar": "my",
    "Simplified Chinese": "zh-Hans",
    "Korean": "ko",
    "French": "fr",
    "German": "de",
    "Spanish": "es",
}


class TranslationError(Exception):
    """A user-facing document translation failure."""


class ProviderAPIError(Exception):
    """A provider configuration or API failure that is eligible for fallback."""

    def __init__(self, provider: str, message: str):
        self.provider = provider
        super().__init__(message)


def get_secret(name: str, default: str | None = None) -> str | None:
    """Read Streamlit Cloud secrets first, then fall back to the environment."""
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.getenv(name, default)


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


def translate_with_azure(text: str, source_language: str, target_language: str) -> str:
    """Translate plain extracted text with Azure Translator Text Translation."""
    api_key = (get_secret("AZURE_TRANSLATOR_KEY", "") or "").strip()
    region = (get_secret("AZURE_TRANSLATOR_REGION", "") or "").strip()
    endpoint = (get_secret(
        "AZURE_TRANSLATOR_ENDPOINT", AZURE_TRANSLATOR_DEFAULT_ENDPOINT
    ) or AZURE_TRANSLATOR_DEFAULT_ENDPOINT).strip()
    if not api_key or not region:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator configuration is missing."
        )

    params = {
        "api-version": "3.0",
        "to": AZURE_LANGUAGE_CODES[target_language],
    }
    if source_language != "Auto Detect":
        params["from"] = AZURE_LANGUAGE_CODES[source_language]

    headers = {
        "Ocp-Apim-Subscription-Key": api_key,
        "Ocp-Apim-Subscription-Region": region,
        "Content-Type": "application/json",
        "X-ClientTraceId": str(uuid.uuid4()),
    }

    try:
        response = requests.post(
            f"{endpoint.rstrip('/')}/translate",
            params=params,
            headers=headers,
            json=[{"text": text}],
            timeout=30,
        )
    except requests.Timeout as exc:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator request timed out."
        ) from exc
    except requests.RequestException as exc:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator network request failed."
        ) from exc

    if response.status_code in {401, 403}:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator authentication or configuration failed."
        )
    if response.status_code == 429:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator rate limit or quota was reached."
        )
    if 500 <= response.status_code:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator is temporarily unavailable."
        )
    if not response.ok:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator rejected the translation request."
        )

    try:
        translated = response.json()[0]["translations"][0]["text"].strip()
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        raise ProviderAPIError(
            "Azure Translator", "Could not read the Azure Translator response."
        ) from exc
    if not translated:
        raise ProviderAPIError(
            "Azure Translator", "Azure Translator returned an empty response."
        )
    return translated


def translate_with_gemini(text: str, source_language: str, target_language: str) -> str:
    api_key = (get_secret("GEMINI_API_KEY", "") or "").strip()
    if not api_key:
        raise ProviderAPIError("Gemini", "Gemini configuration is missing.")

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
    api_key = (get_secret("GROQ_API_KEY", "") or "").strip()
    if not api_key:
        raise ProviderAPIError("Groq", "Groq configuration is missing.")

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
    if provider == "Azure Translator":
        return translate_with_azure(text, source_language, target_language)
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
) -> tuple[str, tuple[str, ...]]:
    if not text.strip():
        raise TranslationError("There is no document content to translate.")
    if source_language != "Auto Detect" and source_language not in LANGUAGES:
        raise TranslationError("The selected source language is not supported.")
    if target_language not in LANGUAGES:
        raise TranslationError("The selected target language is not supported.")
    if provider not in PROVIDERS:
        raise TranslationError("The selected translation provider is not supported.")

    blocks = parse_markdown_blocks(text)
    if not blocks:
        raise TranslationError("There is no document content to translate.")

    providers_used: list[str] = []
    provider_chain = PROVIDERS[PROVIDERS.index(provider) :]
    if not automatic_fallback:
        provider_chain = (provider,)

    def translate_block_text(block_text: str, block_index: int) -> str:
        translated_parts: list[str] = []
        for part in chunk_document(block_text):
            translated = None
            last_error: ProviderAPIError | None = None
            for provider_index, active_provider in enumerate(provider_chain):
                if progress_callback:
                    progress_callback(block_index, len(blocks), active_provider)
                try:
                    translated = translate_text(
                        part, source_language, target_language, active_provider
                    )
                    if active_provider not in providers_used:
                        providers_used.append(active_provider)
                    break
                except ProviderAPIError as exc:
                    last_error = exc
                    if provider_index + 1 < len(provider_chain) and fallback_callback:
                        fallback_callback(
                            block_index,
                            active_provider,
                            provider_chain[provider_index + 1],
                        )
            if translated is None:
                if automatic_fallback:
                    raise TranslationError(
                        "Translation failed with all configured providers."
                    ) from last_error
                raise TranslationError(str(last_error)) from last_error
            translated_parts.append(translated)
        return "\n\n".join(translated_parts)

    translated_blocks: list[DocumentBlock] = []
    for block_index, block in enumerate(blocks, start=1):
        block_type = block.get("type", "paragraph")
        if block_type == "table":
            translated_rows = [
                [translate_block_text(cell, block_index) if cell else "" for cell in row]
                for row in block.get("rows", [])
            ]
            translated_blocks.append({"type": "table", "rows": translated_rows})
        else:
            translated_blocks.append(
                {
                    "type": block_type,
                    "text": translate_block_text(block.get("text", ""), block_index),
                }
            )

    return blocks_to_markdown(translated_blocks), tuple(providers_used)
