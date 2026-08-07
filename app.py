import hashlib
import logging
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from analysis import (
    ANALYSIS_PROVIDERS,
    IMPORTANT_INFORMATION_TASK,
    KEY_POINTS_TASK,
    SUMMARY_TASK,
    DocumentAnalysisError,
    analyze_document,
)
from document_processor import DocumentExtractionError, extract_document
from exporter import create_editable_docx, translated_filename
from translator import LANGUAGES, PROVIDERS, TranslationError, translate_document


load_dotenv()
st.set_page_config(page_title="AI Document Translator", page_icon="🌐", layout="centered")
logger = logging.getLogger(__name__)


def clear_translation() -> None:
    st.session_state.translated_text = ""
    st.session_state.translation_source = None
    st.session_state.translation_target = None
    st.session_state.translation_provider = None
    st.session_state.translation_providers_used = ()


def clear_analysis() -> None:
    st.session_state.analysis_result = ""
    st.session_state.analysis_providers_used = ()


def clear_document_outputs() -> None:
    clear_translation()
    clear_analysis()


def format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


st.title("AI Document Translator")
st.caption("Upload → Extract → Translate in the cloud → Edit → Download DOCX")

uploaded_file = st.file_uploader("Upload PDF or DOCX", type=["pdf", "docx"])

if uploaded_file is None:
    st.info("Upload a PDF or DOCX document to begin.")
else:
    uploaded_bytes = uploaded_file.getvalue()
    suffix = Path(uploaded_file.name).suffix.lower()
    fingerprint = hashlib.sha256(uploaded_bytes).hexdigest()
    file_type = suffix.removeprefix(".").upper()

    st.write(f"**{uploaded_file.name}**")
    st.caption(f"{file_type} • {format_size(len(uploaded_bytes))}")

    if st.session_state.get("upload_fingerprint") != fingerprint:
        try:
            with st.spinner("Extracting document content..."):
                extracted = extract_document(uploaded_bytes, suffix)
            st.session_state.upload_fingerprint = fingerprint
            st.session_state.extracted_text = extracted
            clear_document_outputs()
        except DocumentExtractionError as exc:
            st.error(str(exc))

    if st.session_state.get("upload_fingerprint") == fingerprint:
        st.divider()
        st.subheader("Original Document")
        extracted_text = st.text_area(
            "Extracted content",
            key="extracted_text",
            height=320,
            label_visibility="collapsed",
            help="You can correct the extracted content before translating.",
            on_change=clear_document_outputs,
        )

        st.divider()
        st.subheader("Document Analysis")
        analysis_provider = st.selectbox("Analysis Provider", ANALYSIS_PROVIDERS, index=0)
        analysis_fallback = st.checkbox(
            "Automatically use Groq if Gemini fails",
            value=True,
            disabled=analysis_provider != "Gemini",
        )

        summary_column, points_column, information_column = st.columns(3)
        summarize_clicked = summary_column.button("Summarize", use_container_width=True)
        key_points_clicked = points_column.button("Key Points", use_container_width=True)
        information_clicked = information_column.button(
            "Extract Important Information", use_container_width=True
        )

        question = st.text_input("Ask something about this document")
        ask_clicked = st.button("Ask")

        analysis_task = None
        if summarize_clicked:
            analysis_task = SUMMARY_TASK
        elif key_points_clicked:
            analysis_task = KEY_POINTS_TASK
        elif information_clicked:
            analysis_task = IMPORTANT_INFORMATION_TASK
        elif ask_clicked:
            if question.strip():
                analysis_task = f"Question: {question.strip()}"
            else:
                st.warning("Enter a question about the document first.")

        if analysis_task:
            clear_analysis()
            try:
                with st.spinner("Analyzing document..."):
                    analysis_result, analysis_providers_used = analyze_document(
                        extracted_text,
                        analysis_task,
                        analysis_provider,
                        analysis_fallback,
                        lambda failed, backup: st.warning(
                            f"{failed} unavailable. Trying {backup}..."
                        ),
                    )
                st.session_state.analysis_result = analysis_result
                st.session_state.analysis_providers_used = analysis_providers_used
            except DocumentAnalysisError as exc:
                st.error(str(exc))

        if st.session_state.get("analysis_result"):
            st.markdown("#### Analysis Result")
            st.markdown(st.session_state.analysis_result)
            st.caption(
                "Analyzed using: "
                f"{', '.join(st.session_state.get('analysis_providers_used', ()))}"
            )

        st.divider()
        language_names = list(LANGUAGES)
        source_language = st.selectbox("Source Language", ["Auto Detect", *language_names])
        target_language = st.selectbox("Target Language", language_names, index=1)
        provider = st.radio("Translation Provider", PROVIDERS, horizontal=True, index=0)
        automatic_fallback = st.checkbox(
            "Automatically use backup providers",
            value=True,
        )

        if st.button("Translate Document", type="primary", use_container_width=True):
            if not extracted_text.strip():
                st.error("The document is empty. Add or extract some text before translating.")
            elif source_language == target_language:
                st.warning("Source and target languages must be different.")
            else:
                clear_translation()
                progress = st.progress(0, text="Preparing translation...")
                fallback_status = st.empty()

                def update_progress(current: int, total: int, active_provider: str) -> None:
                    progress.progress(
                        current / total,
                        text=f"Translating block {current} of {total} with {active_provider}...",
                    )

                def show_fallback(section: int, failed_provider: str, backup_provider: str) -> None:
                    fallback_status.warning(
                        f"{failed_provider} unavailable for block {section}. "
                        f"Trying {backup_provider}..."
                    )

                try:
                    translated, providers_used = translate_document(
                        extracted_text,
                        source_language,
                        target_language,
                        provider,
                        automatic_fallback,
                        update_progress,
                        show_fallback,
                    )
                    st.session_state.translated_text = translated
                    st.session_state.translation_source = source_language
                    st.session_state.translation_target = target_language
                    st.session_state.translation_provider = provider
                    st.session_state.translation_providers_used = providers_used
                    provider_summary = ", ".join(providers_used)
                    st.success(
                        f"Translation completed using {provider_summary}. "
                        "Review and edit it before downloading."
                    )
                except TranslationError as exc:
                    st.error(str(exc))
                finally:
                    progress.empty()
                    fallback_status.empty()

        translation_matches_selection = (
            st.session_state.get("translated_text")
            and st.session_state.get("translation_source") == source_language
            and st.session_state.get("translation_target") == target_language
            and st.session_state.get("translation_provider") == provider
        )

        if translation_matches_selection:
            st.divider()
            st.subheader("Translated Document")
            translated_text = st.text_area(
                "Editable translation",
                key="translated_text",
                height=320,
                label_visibility="collapsed",
            )
            providers_used = st.session_state.get("translation_providers_used", ())
            if providers_used:
                st.caption(f"Translated using: {', '.join(providers_used)}")
            try:
                docx_data = create_editable_docx(translated_text, target_language)
                st.download_button(
                    "Download Editable DOCX",
                    data=docx_data,
                    file_name=translated_filename(uploaded_file.name, target_language),
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True,
                )
            except Exception:
                logger.exception("Could not create the translated Word document.")
                st.error("Could not create the translated Word document.")
        elif st.session_state.get("translated_text"):
            st.info("The language selection changed. Translate again to create a matching result.")
