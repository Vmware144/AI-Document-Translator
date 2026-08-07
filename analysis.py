from collections.abc import Callable

from google import genai
from groq import Groq

from translator import (
    GEMINI_MODEL,
    GROQ_MODEL,
    ProviderAPIError,
    chunk_document,
    get_secret,
)


ANALYSIS_PROVIDERS = ("Gemini", "Groq")
SUMMARY_TASK = "Summary"
KEY_POINTS_TASK = "Key Points"
IMPORTANT_INFORMATION_TASK = "Important Information"


class DocumentAnalysisError(Exception):
    """A safe, user-facing document analysis failure."""


def _task_prompt(task: str) -> str:
    if task == SUMMARY_TASK:
        return """Analyze the following document and provide a concise summary.

Requirements:
- Do not invent information.
- Focus only on the document.
- Preserve important facts.
- Mention the main purpose of the document.
- Mention important conclusions or requirements.
- Keep the response easy to read."""
    if task == KEY_POINTS_TASK:
        return """Analyze the following document and list the most important points.

Requirements:
- Use short bullet points.
- Do not invent information.
- Include important requirements, decisions, or obligations.
- Include important dates or deadlines if present."""
    if task == IMPORTANT_INFORMATION_TASK:
        return """Extract important information from the following document.

Use only relevant sections from this list:
- People
- Companies / Organizations
- Dates
- Deadlines
- Amounts / Prices
- Locations
- Important Requirements
- Other Important Information

Only include information that appears in the document. Omit categories that do
not appear. Do not guess or invent information."""
    if task.startswith("Question: "):
        question = task.removeprefix("Question: ").strip()
        return f"""Answer the user's question using only the document provided.

Question: {question}

If the answer cannot be found in the document, say exactly:
"I could not find this information in the document."

Do not guess."""
    if task.startswith("Combine: "):
        original_task = task.removeprefix("Combine: ").strip()
        return f"""Combine the section analyses below into one coherent final response
for this task: {original_task}

Remove repetition. Preserve important facts. Use only information in the section
analyses and do not invent anything."""
    raise ValueError(f"Unsupported document analysis task: {task}")


def _analysis_prompt(document_text: str, task: str) -> str:
    return f"""{_task_prompt(task)}

Document:
---
{document_text}
---

Return only the requested analysis."""


def analyze_with_gemini(document_text: str, task: str) -> str:
    api_key = (get_secret("GEMINI_API_KEY", "") or "").strip()
    if not api_key:
        raise ProviderAPIError("Gemini", "Gemini configuration is missing.")

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=_analysis_prompt(document_text, task),
        )
        result = (response.text or "").strip()
    except Exception as exc:
        raise ProviderAPIError("Gemini", "Gemini analysis request failed.") from exc
    if not result:
        raise ProviderAPIError("Gemini", "Gemini returned an empty analysis.")
    return result


def analyze_with_groq(document_text: str, task: str) -> str:
    api_key = (get_secret("GROQ_API_KEY", "") or "").strip()
    if not api_key:
        raise ProviderAPIError("Groq", "Groq configuration is missing.")

    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "Analyze documents accurately and never invent information.",
                },
                {"role": "user", "content": _analysis_prompt(document_text, task)},
            ],
        )
        result = (completion.choices[0].message.content or "").strip()
    except Exception as exc:
        raise ProviderAPIError("Groq", "Groq analysis request failed.") from exc
    if not result:
        raise ProviderAPIError("Groq", "Groq returned an empty analysis.")
    return result


def _analyze_text(document_text: str, task: str, provider: str) -> str:
    if provider == "Gemini":
        return analyze_with_gemini(document_text, task)
    if provider == "Groq":
        return analyze_with_groq(document_text, task)
    raise ValueError(f"Unsupported analysis provider: {provider}")


def analyze_document(
    document_text: str,
    task: str,
    provider: str = "Gemini",
    automatic_fallback: bool = True,
    fallback_callback: Callable[[str, str], None] | None = None,
) -> tuple[str, tuple[str, ...]]:
    """Analyze ordered chunks and optionally retry failed Gemini calls with Groq."""
    if not document_text.strip():
        raise DocumentAnalysisError("There is no document content to analyze.")
    if provider not in ANALYSIS_PROVIDERS:
        raise DocumentAnalysisError("The selected analysis provider is not supported.")

    providers = (provider,)
    if provider == "Gemini" and automatic_fallback:
        providers = ("Gemini", "Groq")

    used: list[str] = []

    def analyze_one(text: str, active_task: str) -> str:
        last_error: ProviderAPIError | None = None
        for provider_index, active_provider in enumerate(providers):
            try:
                result = _analyze_text(text, active_task, active_provider)
                if active_provider not in used:
                    used.append(active_provider)
                return result
            except ProviderAPIError as exc:
                last_error = exc
                if provider_index + 1 < len(providers) and fallback_callback:
                    fallback_callback(active_provider, providers[provider_index + 1])

        if automatic_fallback and provider == "Gemini":
            raise DocumentAnalysisError(
                "Document analysis failed with all configured providers."
            ) from last_error
        raise DocumentAnalysisError(str(last_error)) from last_error

    chunks = chunk_document(document_text)
    section_results = [analyze_one(chunk, task) for chunk in chunks]
    if len(section_results) == 1:
        return section_results[0], tuple(used)

    combined = "\n\n".join(
        f"Section {index}:\n{result}"
        for index, result in enumerate(section_results, start=1)
    )
    combined_chunks = chunk_document(combined)
    final_parts = [analyze_one(chunk, f"Combine: {task}") for chunk in combined_chunks]
    return "\n\n".join(final_parts), tuple(used)
