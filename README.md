# Medical Document Verification System

A full-stack application that ingests a primary medical document and a reference document, extracts prescribed medications, and verifies each against the reference using a RAG pipeline.

---

## Quick Start

### Prerequisites
- Docker Desktop (or Docker Engine + Compose)
- A free [Groq API key](https://console.groq.com/keys) (or Anthropic as fallback)

### Setup (under 10 minutes)

```bash
git clone <repo-url>
cd medical-document-verification-system

cp .env.example .env
# Required: set GROQ_API_KEY=gsk_...
# Also set JWT_SECRET_KEY and POSTGRES_PASSWORD to non-empty values

docker compose up --build
```

On backend start, migrations run and the demo user is seeded automatically.

| Service  | URL |
|----------|-----|
| Frontend | http://localhost:5173 |
| Backend  | http://localhost:8000 |
| API docs | http://localhost:8000/docs |

**Demo login:** `demo@medverify.com` / `Demo1234!`

### End-to-end walkthrough

1. Sign in with the demo credentials
2. Upload a primary + reference PDF/DOCX pair
3. Watch the eight pipeline stages advance live (SSE)
4. When status is `done`, click **Open document review**
5. Click a flagged medication to see the cited reference passage

Optional manual re-seed: `docker compose exec backend python scripts/seed.py`

## Architecture Overview

```
┌──────────────┐    HTTP/REST    ┌──────────────────────────┐
│   Frontend   │ ─────────────► │   FastAPI Backend         │
│  React/Vite  │                │   (auth, upload, SSE)     │
│  TailwindCSS │ ◄──────── SSE  └────────────┬─────────────┘
└──────────────┘                             │ enqueue
                                             ▼
                                    ┌─────────────────┐
                                    │  Celery Worker  │
                                    │  (pipeline)     │
                                    └────────┬────────┘
                    ┌────────────────────────┼───────────────┐
                    ▼                        ▼               ▼
             ┌────────────┐        ┌──────────────┐  ┌───────────┐
             │ PostgreSQL │        │    Redis     │  │   Groq /   │
             │  +pgvector │        │  (broker)    │  │ Anthropic  │
             └────────────┘        └──────────────┘  └───────────┘
```

### Services (`docker-compose.yml`)
| Service    | Image / Build              | Role                                      |
|------------|----------------------------|-------------------------------------------|
| `postgres` | `pgvector/pgvector:pg16`   | Primary data store + vector search        |
| `redis`    | `redis:7-alpine`           | Celery broker & result backend            |
| `backend`  | `./backend`                | FastAPI API server                        |
| `worker`   | `./backend`                | Celery worker — runs the pipeline stages  |
| `frontend` | `./frontend`               | React/Vite SPA                            |

---

## Database Schema

### `users`
| Column            | Type           | Notes                    |
|-------------------|----------------|--------------------------|
| `id`              | UUID PK        |                          |
| `email`           | VARCHAR(255)   | Unique, indexed          |
| `hashed_password` | VARCHAR(255)   | bcrypt                   |
| `created_at`      | TIMESTAMPTZ    |                          |

### `documents`
| Column         | Type              | Notes                                 |
|----------------|-------------------|---------------------------------------|
| `id`           | UUID PK           |                                       |
| `user_id`      | UUID FK → users   | Ownership enforced at query layer     |
| `kind`         | ENUM              | `primary` or `reference`              |
| `filename`     | VARCHAR(512)      |                                       |
| `storage_path` | VARCHAR(1024)     | Absolute path inside container        |
| `content_hash` | VARCHAR(64)       | SHA-256, used for dedup (Step 4)      |
| `uploaded_at`  | TIMESTAMPTZ       |                                       |

### `jobs`
| Column                  | Type              | Notes                         |
|-------------------------|-------------------|-------------------------------|
| `id`                    | UUID PK           |                               |
| `user_id`               | UUID FK → users   | Ownership filter applied here |
| `primary_document_id`   | UUID FK → docs    |                               |
| `reference_document_id` | UUID FK → docs    |                               |
| `status`                | ENUM              | pending/running/done/failed   |
| `created_at`            | TIMESTAMPTZ       |                               |

### `job_stages`
Powers real-time pipeline visibility via SSE.

| Column          | Type            | Notes                            |
|-----------------|-----------------|----------------------------------|
| `id`            | UUID PK         |                                  |
| `job_id`        | UUID FK → jobs  |                                  |
| `stage_name`    | VARCHAR(100)    | e.g. `parsed`, `embedded`, …     |
| `status`        | ENUM            | pending/running/done/failed      |
| `started_at`    | TIMESTAMPTZ     |                                  |
| `finished_at`   | TIMESTAMPTZ     |                                  |
| `error_message` | TEXT            | Populated on failure             |

### `reference_chunks`
| Column                  | Type              | Notes                         |
|-------------------------|-------------------|-------------------------------|
| `id`                    | UUID PK           |                               |
| `reference_document_id` | UUID FK → docs    |                               |
| `content`               | TEXT              |                               |
| `embedding`             | VECTOR(1536)      | text-embedding-3-small        |
| `section_label`         | VARCHAR(512)      | Drug/section header           |
| `page_number`           | INTEGER           |                               |
| `metadata`              | JSON              |                               |

### `extracted_entities`
| Column       | Type            | Notes                     |
|--------------|-----------------|---------------------------|
| `id`         | UUID PK         |                           |
| `job_id`     | UUID FK → jobs  |                           |
| `drug_name`  | VARCHAR(255)    |                           |
| `dose`       | VARCHAR(100)    |                           |
| `unit`       | VARCHAR(50)     |                           |
| `route`      | VARCHAR(100)    |                           |
| `frequency`  | VARCHAR(100)    |                           |
| `duration`   | VARCHAR(100)    |                           |
| `indication` | VARCHAR(512)    |                           |
| `source_page`| INTEGER         |                           |

### `verifications`
| Column           | Type                    | Notes                      |
|------------------|-------------------------|----------------------------|
| `id`             | UUID PK                 |                             |
| `entity_id`      | UUID FK → entities      | 1:1                         |
| `status`         | ENUM                    | supported/contradicted/unsupported |
| `explanation`    | TEXT                    |                             |
| `cited_chunk_id` | UUID FK → ref_chunks    | Nullable                    |
| `confidence`     | FLOAT                   | 0–1, nullable               |

### `summaries`
| Column         | Type            |
|----------------|-----------------|
| `id`           | UUID PK         |
| `job_id`       | UUID FK → jobs  |
| `summary_text` | TEXT            |

### `critical_points`
| Column          | Type            |
|-----------------|-----------------|
| `id`            | UUID PK         |
| `job_id`        | UUID FK → jobs  |
| `text`          | TEXT            |
| `source_excerpt`| TEXT            |

---

## Key Design Decisions

### Transaction boundary (Step 2 — required by §3.3)
`POST /documents/upload` does the following:

1. Validate file types (PDF/DOCX only) and read bytes into memory.
2. Write both files to the shared `uploads` volume.
3. In a **single DB transaction**, insert: primary document, reference document, job row, and all eight `job_stages` rows (status=`pending`).
4. **Commit** the transaction.
5. **Then** call `process_job.delay(job_id)` — Celery enqueue happens only after commit so the worker never races a missing job row.
6. Return `{ job_id }` immediately (HTTP never waits on the pipeline).

If the DB transaction fails, the transaction is rolled back and any files already written are deleted. If Celery enqueue fails after commit, the job is marked `failed` so it cannot hang in `pending`.

### Async pipeline (Step 2–3)
The Celery worker advances stages in order:  
`parsed → chunked → embedded → summarized → key points extracted → entities extracted → verified → done`.

| Stage | Status |
|-------|--------|
| `parsed` | **Real** — PDF/DOCX text extraction with page markers |
| `chunked` | **Real** — monograph/section header splitting + content_hash cache |
| `embedded` | **Real** — FastEmbed `BAAI/bge-small-en-v1.5` (384-d) into pgvector |
| `summarized` | **Real** — LLM summary stored in `summaries` |
| `key points extracted` | **Real** — grounded critical points in `critical_points` |
| `entities extracted` | **Real** — Pydantic-validated medications in `extracted_entities` |
| `verified` | **Real** — RAG retrieval + Supported/Contradicted/Unsupported |
| `done` | Marker stage |

Stage start/end updates `job_stages` with timestamps. On exception the stage and job are marked `failed` with `error_message` — jobs never stay stuck in `running`.

Live progress: `GET /jobs/{id}/stream` (SSE) polls the DB every 0.5s.  
Refresh-safe snapshot: `GET /jobs/{id}` includes stages plus summary / critical points / entities when present.

Structured logs: each stage emits `stage_start` / `stage_end` with `job_id`, stage name, duration, and outcome.

To artificially fail a stage for testing, set `FAIL_STAGE=<stage_name>` on the worker (e.g. `FAIL_STAGE=embedded`) and restart it.

### Summary tone & length (Step 3)
The summarizer targets **~150–250 words** of plain language for a patient/caregiver audience: neutral, non-alarmist, no invented clinical advice. Prompt constraints require using only information present in the primary document.

**Default LLM:** Groq `openai/gpt-oss-120b` via the OpenAI-compatible API (`GROQ_API_KEY`). (Llama 3.3 was retired on Groq’s free/dev tier in Aug 2026.) Optional fallback: Anthropic `claude-3-5-haiku-20241022` if `ANTHROPIC_API_KEY` is set and Groq is not. For a faster/cheaper Groq option set `GROQ_MODEL=openai/gpt-oss-20b`.

### Critical points definition & ranking (Step 3)
**Critical** means patient must-not-miss items already written in the primary document: dose timing, duration limits, side effects to report immediately, hold/stop instructions, and follow-up/lab checks. The system does **not** invent clinical advice.

Points are returned in safety-priority order: (1) immediate safety warnings, (2) timing/administration constraints, (3) duration limits, (4) follow-ups — capped at ~8. Each point requires a `source_excerpt`; after the LLM call, any point whose excerpt fails a grounding check (substring / token overlap against the source text) is **dropped** before DB write.

### Reference document selection
Upload accepts a primary + reference pair each run (matches the provided assignment assets). The schema already keys jobs and chunks by `reference_document_id` and caches embeddings by `content_hash`, so a future “select from an institutional reference library” UI can reuse stored monographs without re-embedding. Building that library picker was deferred in favor of the verification pipeline.

### User ownership
Every query against `documents`, `jobs`, `reference_chunks`, `extracted_entities`, `verifications`, `summaries`, and `critical_points` applies a `WHERE user_id = :current_user_id` filter derived from the JWT. This is enforced at the SQLAlchemy query layer, not just at the route level. A cross-user isolation test in `tests/test_auth.py` proves user B cannot access user A's job.

### Retrieval relevance threshold (Step 4)
The constant `RETRIEVAL_RELEVANCE_THRESHOLD = 0.45` (cosine similarity = `1 - cosine_distance`) is defined in `app/pipeline/retrieve.py` / used by `app/pipeline/verify.py`. Entities whose top-k chunks all fall below this threshold are marked `unsupported` with an explicit “no supporting passage found” note rather than letting the LLM speculate.

**Why 0.45:** local `bge-small` cosine scores are typically lower than OpenAI `text-embedding-3-small`. 0.45 filters clear mismatches while still admitting on-topic monographs; raise it if you see false supported/contradicted calls on weak retrieval.

### Embeddings tradeoff (Step 4)
Tech-stack preference was OpenAI `text-embedding-3-small` (1536-d). To keep the stack free/no card, embeddings use **FastEmbed** `BAAI/bge-small-en-v1.5` (384-d) stored in pgvector. Schema migration `0002` resizes the vector column. This is an intentional scope tradeoff, called out here rather than left silent.

### Chunking strategy (Step 4)
Reference document chunks are split on drug/section headers (ALL-CAPS lines, labeled `Drug:`/`Monograph:` headers, numbered drug titles) rather than fixed token windows, preserving monograph coherence for accurate retrieval. Chunks are cached per `reference_document_id` and reused across jobs when the same `content_hash` already has embedded chunks.

### LLM output validation
Entity extraction uses a Pydantic schema validated against the LLM JSON output. On a validation failure the prompt is retried once with the validation error appended. If the second attempt also fails the stage is explicitly marked `failed` — never silently swallowed.

### Document view rendering (Step 5)
Primary documents are shown as **extracted plain text** (with `[Page N]` markers), not via `react-pdf`/PDF.js.  
**Tradeoff:** avoids a DOCX→PDF conversion pipeline and works for both PDF and DOCX with the same UI; loses original pagination/layout fidelity. Citations surface the reference **section label**, **page number** (when available), and quoted passage in a side panel when a flagged issue is clicked (deep-link into a rendered reference PDF is Extra Credit and deferred).

### Optimistic UI
The upload page sets a local “Processing…” state **before** the upload HTTP request returns, then navigates to the live pipeline page as soon as `{job_id}` arrives.

### Traceable logging
A reviewer can follow one document through worker/backend logs using `job_id`:

| Log marker | Meaning |
|------------|---------|
| `journey=ingest` | Upload accepted / context built |
| `stage_start` / `stage_end` | Each pipeline stage with duration + outcome |
| `journey=extract` | Summary / critical points / entities |
| `journey=retrieve_verify` | RAG verification |
| `journey=complete` | Job finished |

Example: `docker compose logs -f worker | findstr job_id=` (PowerShell) or `grep job_id=`.

### Async pipeline
Upload returns `{job_id}` immediately. All processing runs in the Celery worker (`worker` service). The HTTP request is never blocked waiting for LLM calls.

### Retrieval evaluation approach (Step 4 scope note)
Manual / fixture spot-check: for a deliberately wrong Warfarin dose (20 mg vs monograph 2–5 mg), retrieval is expected to surface the Warfarin monograph in the top-3 results and verification returns `contradicted` with a citation (`tests/test_rag.py`). Full automated retrieval eval across the assignment’s primary document is deferred as intentional time-box scope-limiting, not an unnoticed gap.

---

## What was deferred and why

| Deferred item | Reason |
|---------------|--------|
| Deep-link citations into rendered reference PDF | Extra Credit — out of scope until Steps 1–5 done |
| Duplicate upload detection | Extra Credit — out of scope |
| Reference library / “select existing formulary” UI | Upload-pair UX ships now; schema already supports reuse later |
| PDF.js / DOCX→PDF conversion | Chose extracted-text review pane under time pressure |
| JWT refresh rotation | Brief: no refresh rotation |
| Separate vector DB | Brief: no extra infrastructure |
| Full semantic retrieval eval suite | Time-boxed; fixture + manual check documented |

---

## Known Issues

- Frontend production image uses `serve`; prefer Nginx behind a reverse proxy in real deployments.
- First `embedded` stage may be slow while FastEmbed downloads `bge-small` weights into the worker container.
- Groq free-tier rate limits can fail GenAI stages under burst load; retry the upload or switch `GROQ_MODEL=openai/gpt-oss-20b`.
- Unit tests use SQLite (no pgvector); RAG similarity queries need the Docker Postgres stack.
- No auth rate limiting / refresh tokens in this version.
- Empty `POSTGRES_PASSWORD` / `JWT_SECRET_KEY` in `.env` will break or weaken the stack — set real values before demoing.

---

## Running Tests

```bash
docker compose exec backend pytest tests/ -v
```
