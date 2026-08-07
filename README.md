# AI Document Translator V1

A lightweight local Streamlit demo for:

`Upload → Extract → Translate with Azure, Gemini, or Groq → Edit → Export DOCX`

No AI model runs locally. Docling processes the uploaded PDF or DOCX locally for
text extraction. When you click **Translate Document**, the extracted document
content is sent to the selected cloud translation provider. Azure Translator Text
Translation is the default, with per-section fallback to Gemini and then Groq.

## Windows PowerShell setup

Open PowerShell in the `ai-document-translator` folder and run:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Open `.env` and add credentials for the providers you want to use:

```text
AZURE_TRANSLATOR_KEY=your_real_azure_translator_key
AZURE_TRANSLATOR_REGION=your_azure_region
AZURE_TRANSLATOR_ENDPOINT=https://api.cognitive.microsofttranslator.com
GEMINI_API_KEY=your_real_api_key
GROQ_API_KEY=your_real_groq_api_key
```

Never commit or share `.env`. It is excluded by `.gitignore`.

For Streamlit Community Cloud, add the same values in the app's **Settings →
Secrets** using TOML syntax:

```toml
AZURE_TRANSLATOR_KEY = "your_azure_translator_key"
AZURE_TRANSLATOR_REGION = "your_azure_region"
AZURE_TRANSLATOR_ENDPOINT = "https://api.cognitive.microsofttranslator.com"
GEMINI_API_KEY = "your_gemini_api_key"
GROQ_API_KEY = "your_groq_api_key"
```

Streamlit secrets take precedence when present; local environment variables are
used as the fallback.

Run the app:

```powershell
streamlit run app.py
```

Streamlit should open automatically at `http://localhost:8501`.

## What Version 1 does

- Uploads PDF and DOCX files and shows their name, type, and size.
- Extracts structured Markdown with Docling.
- Summarizes documents, extracts key points and important information, and answers questions using Gemini with optional Groq fallback.
- Translates supported languages, including automatic source-language detection.
- Uses Azure Translator Text Translation by default, with automatic per-section fallback to Gemini and Groq.
- Splits large documents into ordered sections and shows translation progress.
- Keeps the translation editable across Streamlit reruns.
- Translates Markdown block content while preserving headings, paragraphs, lists, and simple tables.
- Exports recognizable Word structure with language-coded filenames such as `contract_th_translated.docx`.

## Limitations

- Original page layout, fonts, images, and complex PDF formatting are not recreated.
- Scanned documents depend on Docling's extraction/OCR capabilities.
- Chunk boundaries can reduce translation context between distant sections.
- Gemini or Groq output may occasionally alter Markdown structure or require human correction.
- Translation requires an internet connection, configured provider credentials, and available API quota. Extracted content is sent only to the cloud provider used for each section.
- There is no document history, authentication, cloud storage, summarization, Q&A, or production deployment support.
