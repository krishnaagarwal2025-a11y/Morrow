# Morrow

> A local-first, document-grounded AI system for automatically indexing documents and answering natural-language questions using semantic and hybrid retrieval.

**Windows beta (v0.1.0-beta.1).** Install Morrow on your PC using the [Windows setup guide](#first-time-windows-setup). The public landing page provides project information and links. Document indexing and query processing run locally on your PC.

The current Windows setup has passed offline indexing and Qwen answer/citation checks. A clean Windows guest passed dependency installation, offline embedding and Qwen generation, but the full indexing check timed out in that guest. Clean-install compatibility is still being validated.

Morrow is a learning-focused RAG (Retrieval-Augmented Generation) system designed to turn a collection of local documents into searchable knowledge.

Instead of manually organizing information into a knowledge base, Morrow can ingest documents, extract their content, split them into chunks, generate vector embeddings, store them in PostgreSQL with pgvector, retrieve relevant information using hybrid search, and pass the retrieved context to a local language model to generate grounded answers.

The project is being developed primarily as an engineering and learning project, with an emphasis on understanding how document ingestion, embeddings, vector databases, information retrieval, RAG pipelines, local LLMs, and evaluation systems work together.

---

## Table of Contents

- [Overview](#overview)
- [Motivation](#motivation)
- [Core Architecture](#core-architecture)
- [How Morrow Works](#how-morrow-works)
- [Current Features](#current-features)
- [Supported Documents](#supported-documents)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Database Design](#database-design)
- [Retrieval System](#retrieval-system)
- [RAG Pipeline](#rag-pipeline)
- [Automatic Folder Synchronization](#automatic-folder-synchronization)
- [Evaluation](#evaluation)
- [Running Morrow](#running-morrow)
- [Environment Configuration](#environment-configuration)
- [Development Milestones](#development-milestones)
- [Current Limitations](#current-limitations)
- [Roadmap](#roadmap)
- [Learning Goals](#learning-goals)
- [License](#license)

---

# Overview

Morrow is a local-first document question-answering system.

The system accepts documents such as:

- PDF
- DOCX
- TXT
- Markdown

and processes them through an ingestion and retrieval pipeline.

At a high level:

```text
Local Documents
       │
       ▼
Document Extraction
       │
       ▼
Chunking
       │
       ▼
Embedding Generation
       │
       ▼
PostgreSQL + pgvector
       │
       ▼
Hybrid Retrieval
(Vector + Keyword + RRF)
       │
       ▼
Relevant Context
       │
       ▼
Local LLM
       │
       ▼
Grounded Answer + Sources
```

---

# Motivation

People already store important notes, reports, assignments, and PDFs across local folders. Manually searching across files is slow, and uploading private documents to cloud AI tools isn't always desirable.

Morrow keeps your files, vector database, and LLM inference local on your machine while preserving source transparency (filename, page number when available, and chunk/rank details).

---

# Core Architecture

Morrow separates **document ingestion** from **question answering** so that embeddings are computed once at index time and reused across queries:

- **Ingestion:** `extract_document()` → `chunk_document()` → `get_embedder().embed_texts()` → transactional PostgreSQL insert (`documents` + `chunks`).
- **Retrieval & Generation:** query embedding + PostgreSQL full-text search → Reciprocal Rank Fusion (`search_hybrid_rrf`) → `build_context()` → `build_rag_prompt()` → Ollama `/api/generate` → formatted answer + sources.

Keeping the embedding model (`all-MiniLM-L6-v2`) independent from the local Ollama generation model (`qwen3.5:4b`) means changing the generation LLM does not require re-embedding existing documents.

---

# How Morrow Works

1. **Extract:** Reads `.pdf` (page-by-page), `.docx` (paragraph-by-paragraph), `.txt`, or `.md` files.
2. **Chunk:** Splits text into ~500-word chunks with 100-word overlap (`chunker.py`). PDF chunks stay within page boundaries.
3. **Embed:** Encodes each chunk into a 384-dimensional vector using `SentenceTransformer("all-MiniLM-L6-v2")`.
4. **Store:** Saves document metadata and chunks inside a single PostgreSQL transaction, using SHA-256 `file_hash` to block duplicate indexing.
5. **Retrieve:** Runs both `pgvector` cosine similarity search (with `min_similarity` relevance filtering) and PostgreSQL keyword full-text search, then merges rankings with Reciprocal Rank Fusion (`rrf_k=60`).
6. **Generate:** Passes retrieved passages into a strict grounding prompt for local Ollama inference, returning the answer, source references, and retrieved context.

---

# Current Features

- Upload and index documents from the Streamlit UI (`app.py`)
- View indexed documents with chunk counts and delete with confirmation
- User-selectable **Folder Watcher** in Streamlit (`Browse...` inline folder picker, `Set Folder`, `Start`/`Stop Watcher`, `Rescan Folder`)
- Background folder synchronization (`watchdog`) for create, modify, rename/move, and delete events
- SHA-256 duplicate document detection
- Hybrid retrieval (pgvector semantic search + PostgreSQL FTS + RRF)
- Early relevance gate (`min_similarity`) to skip unnecessary LLM calls on off-topic queries
- Grounded answers with source filename, page number, chunk ID, and RRF rank details

---

# Supported Documents

| Format | Extractor | Page Metadata |
| --- | --- | --- |
| `.pdf` | PyMuPDF (`pymupdf`) | Page numbers preserved |
| `.docx` | `python-docx` | `None` |
| `.txt` | Python UTF-8 reader | `None` |
| `.md` | Python UTF-8 reader | `None` |

---

# Technology Stack

- **Language:** Python 3.13
- **UI:** Streamlit (`app.py`)
- **PDF & DOCX Parsing:** `PyMuPDF`, `python-docx`
- **Embeddings:** `sentence-transformers` (`all-MiniLM-L6-v2`, 384 dimensions)
- **Database:** PostgreSQL 18 + `pgvector` (`psycopg`)
- **Local LLM:** Ollama HTTP API (`/api/generate` with `qwen3.5:4b`)
- **Folder Sync:** `watchdog`
- **Testing:** `pytest`

---

# Project Structure

```text
Morrow/
├── .streamlit/config.toml     # Local-only UI binding (localhost) & telemetry disabled
├── app.py                     # Main Streamlit application
├── pytest.ini                 # Pytest config (testpaths = tests)
├── requirements.txt           # Python dependencies
├── documents/                 # Default watched documents folder
├── samples/                   # Sample files (.pdf, .docx, .txt, .md)
├── src/
│   ├── database/              # Connection, transactional ingestion, repository, retrieval
│   ├── document_ingestion/    # Format extractors and word-based chunker
│   ├── embeddings/            # Offline-first thread-safe Embedder (all-MiniLM-L6-v2)
│   ├── file_watcher/          # Watchdog handler, initial_scan, WatcherManager
│   ├── rag/                   # Context builder, prompt, Ollama client, source formatter, RAGPipeline
│   └── ui/                    # Early UI prototype
├── tests/                     # Automated pytest lifecycle test
├── manual_tests/              # Standalone developer verification scripts
└── evaluation/                # Retrieval, citation, and answer-quality scripts + JSON datasets
```

---

# Database Design

- **`documents`**: stores `id`, `filename`, `file_path`, `file_type`, `created_at`, and `file_hash` (with a unique constraint on `file_hash`).
- **`chunks`**: stores `id`, `document_id` (foreign key referencing `documents(id)` with `ON DELETE CASCADE`), `chunk_index`, `text`, `page_number`, `word_count`, and `embedding` (`vector`).

---

# Retrieval System

Morrow combines two complementary retrieval signals in `src/database/retrieval.py`:

- **Semantic Search (`search_similar_chunks`):** Uses `pgvector` cosine distance (`<=>`) and supports `min_similarity` filtering.
- **Keyword Search (`search_keyword_chunks`):** Uses PostgreSQL `to_tsvector('english', chunks.text)` and `plainto_tsquery('english', ...)` ranked with `ts_rank`.
- **Hybrid Ranking (`search_hybrid_rrf`):** Fuses the vector and keyword rankings via Reciprocal Rank Fusion ($\sum \frac{1}{60 + \text{rank}}$) without mixing incompatible raw score scales.

---

# RAG Pipeline

`RAGPipeline` (`src/rag/rag_pipeline.py`) orchestrates:

1. `search_hybrid_rrf(..., candidate_k=max(top_k * 4, 20), min_similarity=self.min_similarity, max_per_doc=2)` for balanced multi-document retrieval with single-document backfill
2. Short-circuit return if no chunks pass retrieval/relevance filtering
3. `build_context()` to format numbered source blocks (`SOURCE 1`, `SOURCE 2`, ...)
4. `build_rag_prompt()` to instruct the model to ground answers in retrieved context and cite sources inline (`[Source N]`)
5. `generate_response()` (`src/rag/llm.py`) to call Ollama `http://localhost:11434/api/generate`
6. `format_sources()` to attach filename, page number, chunk ID, and RRF rank metadata

---

# Automatic Folder Synchronization

`src/file_watcher/watcher.py` monitors a folder using `watchdog`:

- Runs an initial scan (`initial_scan`) to ingest unindexed files and update moved paths matched by SHA-256 hash.
- Handles `on_created`, `on_modified`, `on_moved`, and `on_deleted` events with per-file debouncing (`1.0s`).
- Exposed directly inside Streamlit via `WatcherManager`, or runnable standalone via CLI:

```powershell
python -m src.file_watcher.watcher
```

---

# Evaluation

Evaluation scripts and datasets live in `evaluation/`:

- `evaluation/retrieval/` — vector, keyword, and RRF recall benchmarks (`datasets/hybrid_questions.json`)
- `evaluation/answer_quality_eval.py` — answerable vs. unanswerable abstention checks
- `evaluation/citation_eval.py` — page-level citation checks against `sample.pdf`

---

# Running Morrow

## First-time Windows setup

Download the [beta source archive](https://github.com/krishnaagarwal2025-a11y/Morrow/releases/tag/v0.1.0-beta.1) and extract it to a writable folder, or clone this repository. Install Python 3.13, the [Microsoft Visual C++ x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/), PostgreSQL with [pgvector for Windows](https://github.com/pgvector/pgvector#windows), and [Ollama for Windows](https://docs.ollama.com/windows). Run the following from the Morrow checkout while online. Add PostgreSQL's `bin` folder to `PATH` if PowerShell cannot find `psql` or `createdb`.

1. Create the Python environment and install the packages.

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   New-Item -ItemType Directory -Path documents -Force | Out-Null
   ```

2. Start PostgreSQL and create a dedicated empty database. Apply Morrow's schema with an administrator or database owner allowed to enable pgvector. Set the connection values in your local `.env` as described under [Environment Configuration](#environment-configuration).

   ```powershell
   createdb -U postgres Morrow
   psql -U postgres -d Morrow -f src/database/schema.sql
   ```

3. Start Ollama and download both models before going offline. The first command downloads the generation model. The second caches the separate embedding model.

   ```powershell
   ollama pull qwen3.5:4b
   .\.venv\Scripts\python.exe -c "from src.embeddings.embedder import Embedder; Embedder()"
   ```

## Run after setup

With PostgreSQL running, start Ollama from a separate PowerShell window in local-only mode. If the Ollama tray app is already running, exit it before starting the local command.

```powershell
$env:OLLAMA_NO_CLOUD = "1"
ollama serve
```

Start Morrow from the checkout with the embedding cache in offline mode, then open [the local workspace](http://localhost:8501/workspace).

```powershell
$env:HF_HUB_OFFLINE = "1"
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The workspace binds to localhost. Use it on the same PC where your documents, PostgreSQL and Ollama are installed.

If Ollama reports a CPU buffer allocation failure, free up system memory and Windows commit headroom, then retry.

## Developer verification

Run the lifecycle test only against a disposable database and a test checkout because it writes to the watched folder and index.

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -v
```

## Code context for coding agents

[Fullerenes](https://github.com/codebreaker77/Fullerenes) is an optional developer tool. It builds a local SQLite graph of Morrow's source so coding agents can request targeted context under a token budget. It does not change the prompts or token limits used by Morrow's document-answering model.

With Node.js 24 and npm installed, run these commands from the checkout:

```powershell
npm ci
npm run context:index
npm run context:query -- "Where does Morrow generate a cited answer?"
npm run context:stats
```

Run `npm run context:index` again after code changes. Queries default to a 1,200-token context budget. The index follows `.gitignore`, which excludes local documents, sample files, evaluation datasets, and environment files. The graph stays in `.fullerenes/`. To connect a coding agent over MCP, configure its stdio server to run `npm --silent run context:mcp` with the Morrow checkout as its working directory.

---

# Environment Configuration

Create a `.env` file in the project root with your local PostgreSQL connection variables (never commit `.env`):

```env
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_NAME=Morrow
DATABASE_USER=your_postgres_user
DATABASE_PASSWORD=your_postgres_password
```

---

# Development Milestones

- Document extraction (`.pdf`, `.docx`, `.txt`, `.md`) and page-aware chunking
- `all-MiniLM-L6-v2` embeddings and PostgreSQL + `pgvector` storage
- SHA-256 deduplication and transactional ingestion
- Hybrid retrieval using RRF + local Ollama RAG pipeline
- Watchdog folder synchronization and automated lifecycle test
- Streamlit UI with chunk counts, user-selectable folder watcher, `qwen2.5:1.5b`, and `min_similarity` relevance gate

---

# Current Limitations

- **No OCR:** Image-only / scanned PDFs will not yield text without an OCR step.
- **DOCX chunking granularity:** `docx_extractor.py` emits each paragraph individually, so short paragraphs become separate chunks rather than merged 500-word blocks.
- **Scale indexes:** No HNSW/IVFFlat vector index or GIN full-text index is currently defined in PostgreSQL (fast for small/medium local collections; worth adding for larger corpora).
- **Non-recursive watcher:** Folder watching monitors only the top-level selected folder (`recursive=False`).

---

# Roadmap

- Optional OCR support for scanned PDFs
- Expanded retrieval and citation evaluation datasets
- Paragraph merging for `.docx` chunking
- Vector (HNSW) and GIN full-text indexes for larger document sets

---

# Learning Goals

Morrow is built step by step as a hands-on engineering project to deeply understand text extraction, chunking trade-offs, dense embeddings, relational + vector storage, hybrid search (RRF), prompt grounding, filesystem synchronization, and systematic evaluation.

---

# License

Licensed under the [MIT License](LICENSE).
