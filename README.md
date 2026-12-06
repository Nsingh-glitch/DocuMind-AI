![DocuMind AI Banner](docs/assets/hero-banner.svg)

<p align="center">
  <a href="https://docu-mind-ai-chi-one.vercel.app"><img src="https://img.shields.io/badge/Live%20App-Open-84cc16?style=for-the-badge" alt="Live App" /></a>
  <a href="https://documind-ai-dh92.onrender.com/docs"><img src="https://img.shields.io/badge/API%20Docs-Open-0ea5e9?style=for-the-badge" alt="API Docs" /></a>
  <a href="#tech-stack"><img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" /></a>
  <a href="#tech-stack"><img src="https://img.shields.io/badge/React-TypeScript-3178c6?style=for-the-badge&logo=react&logoColor=white" alt="React and TypeScript" /></a>
  <a href="#tech-stack"><img src="https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169e1?style=for-the-badge&logo=postgresql&logoColor=white" alt="PostgreSQL 16 and pgvector" /></a>
  <a href="#tech-stack"><img src="https://img.shields.io/badge/Google-Gemini-8e75b2?style=for-the-badge" alt="Google Gemini" /></a>
  <a href="#local-quick-start"><img src="https://img.shields.io/badge/Docker-Compose-2496ed?style=for-the-badge&logo=docker&logoColor=white" alt="Docker Compose" /></a>
  <a href="#checks"><img src="https://img.shields.io/badge/Tests-85%20passing-22c55e?style=for-the-badge" alt="85 passing tests" /></a>
</p>

DocuMind AI is a multi-tenant AI knowledge workspace for grounded Q&amp;A, multi-document comparison, structured extraction, knowledge-base insights, and version diffing. It also supports encrypted Notion and Google Drive synchronization so teams can bring selected source material into their knowledge bases.

## Core Features

| Feature | What it provides |
| --- | --- |
| **Hybrid RAG AI Chat** | `pgvector` dense embeddings (1536 dimensions) and PostgreSQL `tsvector` lexical search are fused with Reciprocal Rank Fusion (`k=60`), then delivered through real-time SSE with collapsible inline citations. |
| **Multi-Document Comparison** | Side-by-side semantic comparison (`mode: "compare"`) across selected documents in a Knowledge Base. |
| **Structured Data Extraction** | Custom schema fields in `single` and `list` modes, with Map-Reduce windowing across large or multi-document sets and CSV export. |
| **Knowledge Base Insights** | Automated executive summaries, key themes, and cross-document synthesis cached per Knowledge Base. |
| **Document Versioning & Diffing** | Change-aware `v1 -> v2+` versioning on re-upload or external re-sync, with AI-assisted version comparison. |
| **External Integrations (Notion & Google Drive)** | Fernet-encrypted OAuth/token storage in PostgreSQL; Notion Public OAuth 2.0 (including Google sign-in through Notion) and Internal Integration token fallback; Google Drive OAuth with non-sensitive `drive.file` scope and Google Picker API. |
| **Multi-Tenant UX, Profiles & Compliance** | Organization-scoped isolation (`X-Organization-Id`), infinite circular preset avatar carousel (wheel, arrow keys, drag, swipe), unclipped profile popover and Edit Profile modal, Light/Dark theme toggle across all pages (including `/login` and `/register`), Help/Guide (`/help`), FAQ (`/faq`), and public legal pages (`/about`, `/contact`, `/terms`, `/privacy`, `/refund-policy`). |

## Animated Pipeline & Architecture

![DocuMind AI Hybrid RAG Pipeline](docs/assets/rag-pipeline.svg)

### 1. System Architecture

```mermaid
flowchart TB
  subgraph Client["Frontend (Vercel · React + Vite + TS)"]
    UI["Dashboard · Chat · Extract · Integrations"]
    GP["Google Picker SDK"]
  end

  subgraph API["Backend (Render / Docker · FastAPI)"]
    AUTH["Auth & Tenant Layer<br/>JWT + X-Organization-Id"]
    RAG["Hybrid RAG & Compare Engine"]
    EXT["Map-Reduce Extraction & KB Insights"]
    INT["Integrations Service<br/>Fernet Encryption"]
    SSE["SSE Token Streamer"]
  end

  subgraph Workers["Async Ingestion"]
    CEL["Celery Worker (Docker)<br/>Inline Runner (Render)"]
  end

  subgraph Data["Data & Storage Layer"]
    PG[("PostgreSQL 16<br/>pgvector + tsvector")]
    S3[("S3 Storage<br/>MinIO local / Supabase")]
    RED[("Redis<br/>Task Broker")]
  end

  subgraph External["External APIs"]
    GEM["Google Gemini API<br/>Chat + Embeddings"]
    NOT["Notion API<br/>OAuth 2.0 & Pages"]
    GDR["Google Drive API<br/>drive.file + Picker"]
  end

  UI -->|REST + SSE| AUTH
  UI --> GP
  AUTH --> RAG & EXT & INT
  RAG --> SSE --> UI
  AUTH --> CEL
  CEL --> RED
  CEL --> S3 & PG & GEM
  RAG --> PG & GEM
  EXT --> PG & GEM
  INT --> PG & NOT & GDR
  GP --> GDR
```

### 2. Hybrid RAG & SSE Streaming Sequence

```mermaid
sequenceDiagram
  autonumber
  actor U as User (React UI)
  participant A as FastAPI (/api/chat)
  participant G as Gemini API
  participant P as PostgreSQL (pgvector + tsvector)

  U->>A: POST /messages (query, optional document_ids, mode)
  A->>G: Embed query (gemini-embedding-001, 1536d)
  G-->>A: Query vector
  par Semantic Search
    A->>P: Cosine similarity (pgvector) scoped by org_id + kb_id
  and Lexical Search
    A->>P: Full-text ts_rank (tsvector) scoped by org_id + kb_id
  end
  P-->>A: Ranked candidate chunks
  A->>A: Reciprocal Rank Fusion (RRF, k=60) + threshold filter
  A->>G: Stream grounded prompt + top-K context chunks
  loop Real-time SSE
    G-->>A: Token delta
    A-->>U: event: delta
  end
  A-->>U: event: citations (collapsible source metadata)
  A->>P: Persist assistant message + citations
```

### 3. External Sync & Versioning Flow

```mermaid
flowchart LR
  A["Connect Notion<br/>or Google Drive"] --> B["OAuth 2.0 Callback<br/>or Notion Token"]
  B --> C["Fernet Encrypt<br/>Access & Refresh Tokens"]
  C --> D[("integration_connections<br/>PostgreSQL")]
  D --> E["Browse Notion Pages<br/>or Open Google Picker"]
  E --> F["Fetch Content &<br/>Compute Content Hash"]
  F --> G{"Existing Doc &<br/>Hash Changed?"}
  G -->|New File| H["Create Doc v1<br/>Upload to S3"]
  G -->|Changed| I["Create Version v2+<br/>Keep Prior Revision"]
  G -->|Unchanged| J["Skip Re-embedding<br/>Zero Token Waste"]
  H & I --> K["Chunk · Embed · Index<br/>pgvector + tsvector"]
```

### 4. Multi-Tenant Data Model

```mermaid
erDiagram
  USERS ||--o{ MEMBERSHIPS : belongs_to
  ORGANIZATIONS ||--o{ MEMBERSHIPS : has
  ORGANIZATIONS ||--o{ KNOWLEDGE_BASES : owns
  ORGANIZATIONS ||--o{ INTEGRATION_CONNECTIONS : configures
  KNOWLEDGE_BASES ||--o{ DOCUMENTS : contains
  KNOWLEDGE_BASES ||--o| KB_INSIGHTS : caches
  KNOWLEDGE_BASES ||--o{ CONVERSATIONS : hosts
  DOCUMENTS ||--o{ DOCUMENT_CHUNKS : splits_into
  DOCUMENTS ||--o{ DOCUMENT_VERSIONS : tracks
  CONVERSATIONS ||--o{ MESSAGES : stores
```

## Tech Stack

<a id="tech-stack"></a>

| Area | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Backend | FastAPI, Python, Pydantic, SQLAlchemy, Alembic |
| Database & Search | PostgreSQL 16, pgvector, `tsvector` full-text search |
| Queue & Storage | Celery, Redis, S3-compatible storage, MinIO locally |
| AI/ML | Google Gemini chat and embeddings |
| Security | JWT authentication, organization scoping, Fernet encryption for integration credentials |
| Deployment | Docker Compose, Render, Vercel, Supabase-compatible PostgreSQL and S3 storage |
| Testing | pytest, TypeScript checks, Vite production build |

## Project Structure

```text
backend/
├── app/
│   ├── api/                      # FastAPI route handlers
│   ├── services/integrations/    # Notion and Google Drive providers
│   ├── db/                       # SQLAlchemy models and sessions
│   └── workers/                  # Celery ingestion tasks
├── migrations/versions/          # Alembic schema history (0001–0008)
└── tests/                        # Backend tests
frontend/
└── src/
    ├── components/               # Shared UI, navigation, and profile
    ├── auth/                     # Authentication context
    └── pages/
        ├── legal/                # Public policy and company pages
        └── ...                   # Dashboard, Chat, Documents, Extract
docs/
└── assets/                       # Hero banner and architecture diagrams
```

## Local Quick Start & Production Deployment

### Local Quick Start

Requirements: Docker Compose, Node.js, and npm.

1. Copy the environment template and replace its placeholder values:

   ```bash
   cp .env.example .env
   ```

2. Start the `db`, `redis`, `minio`, `api`, and `worker` Compose services:

   ```bash
   docker compose up --build
   ```

   The API container runs `alembic upgrade head` before Uvicorn starts. The API is at `http://localhost:8000`; its Swagger UI is at `http://localhost:8000/docs`.

3. In a separate terminal, start the Vite frontend:

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

   Open `http://localhost:5173`. Configure the frontend API base URL as shown in the environment section when the API is hosted elsewhere.

The Compose file publishes PostgreSQL on host port `5433`, Redis on `6379`, MinIO on `9000`, and the MinIO console on `9001`. Named volumes persist data across `docker compose down`; `docker compose down -v` removes that data.

### Checks

Run from the repository root:

```bash
backend/.venv/bin/pytest -q backend/tests
cd frontend && npx tsc --noEmit && npm run build
```

### Production Deployment

- **Supabase:** use PostgreSQL with the pgvector extension and S3-compatible Storage for document objects.
- **Render:** deploy the FastAPI service and run `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT` as the start command. Configure a worker or the application’s inline task execution mode to match the deployment plan.
- **Vercel:** deploy the frontend and set `VITE_API_BASE_URL` to the public API origin.
- **OAuth:** register production callback URIs for Notion and Google Drive in their respective provider consoles, and set the matching redirect URI values in the API deployment environment.

<details>
  <summary>Environment variables (replace every placeholder; do not use real secrets in this README)</summary>

```dotenv
POSTGRES_PASSWORD=replace-with-a-strong-database-password
JWT_SECRET_KEY=replace-with-at-least-32-random-characters
GEMINI_API_KEY=replace-with-your-gemini-api-key
FRONTEND_URL=http://localhost:5173
INTEGRATIONS_ENCRYPTION_KEY=replace-with-a-generated-fernet-key
GOOGLE_DRIVE_CLIENT_ID=replace-with-google-oauth-client-id
GOOGLE_DRIVE_CLIENT_SECRET=replace-with-google-oauth-client-secret
GOOGLE_DRIVE_REDIRECT_URI=http://localhost:8000/api/integrations/google-drive/oauth/callback
GOOGLE_DRIVE_API_KEY=replace-with-google-picker-api-key
GOOGLE_DRIVE_APP_ID=replace-with-google-cloud-project-number
NOTION_CLIENT_ID=replace-with-notion-oauth-client-id
NOTION_CLIENT_SECRET=replace-with-notion-oauth-client-secret
NOTION_REDIRECT_URI=http://localhost:8000/api/integrations/notion/oauth/callback
VITE_API_BASE_URL=http://localhost:8000
```

`POSTGRES_PASSWORD` and `JWT_SECRET_KEY` are required by the Compose configuration. Keep real credentials in local environment files or a deployment secret manager. Ensure optional Notion variables are passed into the API service by the deployment configuration.

</details>

## Engineering Trade-Offs

### Strengths (Pros)

- A single ACID PostgreSQL store for relational data, `pgvector`, and `tsvector` avoids dual-write drift and the operational overhead of a separate vector database.
- Hybrid RRF (`k=60`) handles both conceptual questions and exact IDs or terms, with grounded inline citations.
- Integrations use Fernet-encrypted credentials, the non-sensitive `drive.file` scope with Google Picker, and organization scoping via `X-Organization-Id`.
- Map-Reduce windowing supports structured extraction over long or multi-document sets without silently truncating the request.
- Dual execution modes support full Celery, Redis, and MinIO locally through Docker Compose, plus inline execution on constrained hosting plans.

### Current Limitations (Cons)

- Free-tier inline task execution on Render can slow concurrent large uploads compared with a dedicated Celery worker pool.
- The embedding throttle (`EMBEDDING_MAX_CHUNKS_PER_MINUTE=80`) protects Gemini quotas but limits bulk-ingestion throughput.
- External integrations are currently pull-based (manual re-sync), rather than real-time webhook push sync.
- Access control is workspace-level rather than granular per-document RBAC.
- JWTs are stored in `localStorage` for simple cross-origin Vercel-to-Render authentication instead of `HttpOnly` cookies with refresh-token rotation.

## Future Scalability Roadmap

| Phase | Scale | Roadmap |
| --- | --- | --- |
| **Phase 1 — Production Hardening** | 1K–10K users | Dedicated Celery/ARQ worker autoscaling with Redis queues; `HttpOnly` SameSite cookies and rotating refresh tokens; incremental chunk diffing on `v2+` revisions to avoid re-embedding unchanged text; scheduled and webhook background sync (`changes.watch` for Drive, webhooks for Notion). |
| **Phase 2 — Retrieval & Performance Scale** | 10K–100K users | PostgreSQL Row-Level Security (RLS) by `organization_id`; tenant partitioning and tuned `pgvector` HNSW indexes; Redis semantic-query caching and sliding-window rate limits; cross-encoder reranking over RRF top-K; pluggable multi-LLM routing (Gemini, Claude, OpenAI, vLLM). |
| **Phase 3 — Enterprise Scale** | 100K+ users | PgBouncer connection pooling and read replicas; optional dedicated vector offload (Qdrant/AlloyDB) beyond ~50M chunks; document-level RBAC, SSO/SAML, SOC 2 audit trails; layout-aware OCR pipelines (Docling/Unstructured) for scanned tables; live Razorpay/Cashfree subscription webhooks connected to the public legal pages. |

## Security Highlights

- Integration access and refresh tokens are encrypted with Fernet before storage.
- Google Drive access uses the least-privilege `drive.file` scope with Picker-based file selection.
- Organization-scoped API access isolates workspace data through `X-Organization-Id`.
- Passwords are stored as salted password hashes, never as plaintext.
- Keep secrets out of source control and use GitHub Push Protection to help catch accidental credential commits.

## Author

**Nikhil Singh** · [GitHub repository](https://github.com/Nsingh-glitch/DocuMind-AI) · [Live app](https://docu-mind-ai-chi-one.vercel.app)
