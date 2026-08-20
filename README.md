# Medical Document Verification System

A full-stack application that ingests a primary medical document and a reference document, extracts prescribed medications, and verifies each against the reference using a RAG pipeline.

---

## Quick Start

### Prerequisites
- Docker & Docker Compose
- An OpenAI or Anthropic API key (required from Step 3 onwards)

### Setup

```bash
# 1. Clone and enter the repository
git clone <repo-url>
cd medical-document-verification-system

# 2. Create your .env file
cp .env.example .env
# Edit .env and fill in your API key(s)

# 3. Start all services
docker compose up --build
```

The stack will be available at:
| Service  | URL                     |
|----------|-------------------------|
| Frontend | http://localhost:5173   |
| Backend  | http://localhost:8000   |
| API docs | http://localhost:8000/docs |

### Seed Demo User

After `docker compose up`, run the seed script once:

```bash
docker compose exec backend python scripts/seed.py
```

**Demo credentials:**
| Field    | Value                  |
|----------|------------------------|
| Email    | `demo@medverify.com`   |
| Password | `Demo1234!`            |

### Try the pipeline (Step 2–3)

1. Set `GROQ_API_KEY` in `.env` (free key from https://console.groq.com/keys), then recreate worker/backend:
   `docker compose up -d --force-recreate backend worker`
2. Log in at http://localhost:5173
3. Upload a primary + reference PDF/DOCX pair
4. Watch stages advance; when done, the job page shows summary, critical points, and medications

Without an API key, GenAI stages (`summarized`, `key points extracted`, `entities extracted`) fail with a clear error on the stage row. `ANTHROPIC_API_KEY` still works as a fallback if Groq is unset.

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
             │ PostgreSQL │        │    Redis     │  │  OpenAI / │
             │  +pgvector │        │  (broker)    │  │ Anthropic │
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

### Critical points grounding (Step 3)
The model must return a `source_excerpt` per point. After the LLM call, any point whose excerpt is not grounded in the source text (substring / token overlap check) is **dropped** before DB write. The prompt forbids adding clinical advice absent from the document.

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

### Async pipeline
Upload returns `{job_id}` immediately. All processing runs in the Celery worker (`worker` service). The HTTP request is never blocked waiting for LLM calls.

### Retrieval evaluation approach (Step 4 scope note)
Manual / fixture spot-check: for a deliberately wrong Warfarin dose (20 mg vs monograph 2–5 mg), retrieval is expected to surface the Warfarin monograph in the top-3 results and verification returns `contradicted` with a citation (`tests/test_rag.py`). Full automated retrieval eval across the assignment’s primary document is deferred as intentional time-box scope-limiting, not an unnoticed gap.

---

## What was deferred and why

| Deferred item                     | Reason                                              |
|-----------------------------------|-----------------------------------------------------|
| Deep-link citations into PDF      | Extra Credit — explicitly out of scope per brief §4 |
| Duplicate upload detection        | Extra Credit — explicitly out of scope per brief §4 |
| JWT refresh rotation              | Brief explicitly says no refresh rotation           |
| Separate vector DB (e.g. Pinecone)| Brief says do not add extra infrastructure          |
| Semantic retrieval eval           | Time-boxed; manual check documented above           |

---

## Known Issues

- The frontend Dockerfile uses `serve` for simplicity; for production use Nginx.
- `aiosqlite` is used only in unit tests as a SQLite stand-in; the pgvector `Vector` column type is skipped in SQLite mode (the column is created without the `vector` type). Full integration tests require the docker-compose stack.
- No rate limiting on auth endpoints in this version.

---

## Running Tests

```bash
# Install test deps locally
pip install -r backend/requirements.txt aiosqlite

# Run
cd backend
pytest tests/ -v
```
