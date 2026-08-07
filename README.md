# AI Document Translator V1

A lightweight local Streamlit demo for:

`Upload → Extract → Translate with Gemini or Groq → Edit → Export DOCX`

No AI model runs locally. Docling processes the uploaded PDF or DOCX locally for
text extraction. When you click **Translate Document**, the extracted document
content is sent to the selected cloud AI provider for translation. Gemini is the
default provider and Groq can be selected directly or used as an automatic backup.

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

Open `.env` and replace the placeholder with your Gemini API key:

```text
GEMINI_API_KEY=your_real_api_key
GROQ_API_KEY=your_real_groq_api_key
```

Never commit or share `.env`. It is excluded by `.gitignore`.

Run the app:

```powershell
streamlit run app.py
```

Streamlit should open automatically at `http://localhost:8501`.

## What Version 1 does

- Uploads PDF and DOCX files and shows their name, type, and size.
- Extracts structured Markdown with Docling.
- Translates supported languages, including automatic source-language detection.
- Uses Gemini by default, with optional Groq selection and automatic per-section fallback.
- Splits large documents into ordered sections and shows translation progress.
- Keeps the translation editable across Streamlit reruns.
- Exports headings, paragraphs, lists, and simple Markdown tables to an editable DOCX.

## Limitations

- Original page layout, fonts, images, and complex PDF formatting are not recreated.
- Scanned documents depend on Docling's extraction/OCR capabilities.
- Chunk boundaries can reduce translation context between distant sections.
- Gemini output may occasionally alter Markdown structure or require human correction.
- Translation requires an internet connection, a valid Gemini API key, and available API quota; document content is sent to Google.
- There is no document history, authentication, cloud storage, summarization, Q&A, or production deployment support.
