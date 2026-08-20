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

### Try the pipeline (Step 2)

1. Log in at http://localhost:5173
2. Open **Upload documents**
3. Upload any PDF/DOCX pair (e.g. the provided medical documents in the repo)
4. Watch the eight stages advance live on the job page
5. Refresh mid-run — status comes from the DB, not memory

To force a stage failure: set `FAIL_STAGE=embedded` in `.env`, recreate the worker (`docker compose up -d --force-recreate worker`), and upload again.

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

### Async pipeline (Step 2)
The Celery worker advances stages in order:  
`parsed → chunked → embedded → summarized → key points extracted → entities extracted → verified → done`.

Each stage is a stub (sleep + no GenAI). Stage start/end updates `job_stages` with timestamps. On exception the stage and job are marked `failed` with `error_message` — jobs never stay stuck in `running`.

Live progress: `GET /jobs/{id}/stream` (SSE) polls the DB every 0.5s.  
Refresh-safe snapshot: `GET /jobs/{id}` reads the same DB state.

Structured logs: each stage emits `stage_start` / `stage_end` with `job_id`, stage name, duration, and outcome.

To artificially fail a stage for testing, set `FAIL_STAGE=<stage_name>` on the worker (e.g. `FAIL_STAGE=embedded`) and restart it.

### User ownership
Every query against `documents`, `jobs`, `reference_chunks`, `extracted_entities`, `verifications`, `summaries`, and `critical_points` applies a `WHERE user_id = :current_user_id` filter derived from the JWT. This is enforced at the SQLAlchemy query layer, not just at the route level. A cross-user isolation test in `tests/test_auth.py` proves user B cannot access user A's job.

### Retrieval relevance threshold (Step 4)
The constant `RETRIEVAL_RELEVANCE_THRESHOLD = 0.75` (cosine similarity) is defined in `app/pipeline/verify.py`. Entities whose top-k chunks all fall below this threshold are marked `unsupported` with an explicit note rather than letting the LLM speculate. The value was chosen conservatively to avoid false negatives on closely named drugs.

### Chunking strategy (Step 4)
Reference document chunks are split on drug/section headers (regex on ALL-CAPS or bold paragraph markers) rather than fixed token windows, preserving monograph coherence for accurate retrieval.

### LLM output validation
Entity extraction uses a Pydantic schema validated against the LLM JSON output. On a validation failure the prompt is retried once with the validation error appended. If the second attempt also fails the stage is explicitly marked `failed` — never silently swallowed.

### Async pipeline
Upload returns `{job_id}` immediately. All processing runs in the Celery worker (`worker` service). The HTTP request is never blocked waiting for LLM calls.

### Retrieval evaluation approach (Step 4 scope note)
Manual spot-check: for each of the 3 known-contradicted medications in `primary_document_medical.docx`, the correct reference monograph was confirmed to appear in the top-3 cosine-similarity results. Full automated retrieval eval is deferred as out of scope for the time budget.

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
