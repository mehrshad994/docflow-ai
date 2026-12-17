# DocFlow AI — Architecture

**Status:** Phase 0 deliverable · Last updated: 2026-12-16

---

## 1. Style

**Modular monolith** — one deployable FastAPI application with strictly bounded
top-level packages. A modular monolith was chosen over microservices because the
MVP has one team, one database and one deployment; package boundaries keep a
later split possible without paying distributed-systems costs today.

```
                        ┌──────────────────────────────────────────────┐
                        │                 FastAPI app                  │
   HTTP client ───────► │  api/routes/*   (auth, documents, extraction, │
                        │                 validation, approvals,        │
                        │                 organizations, dashboard)     │
                        └───────┬──────────────────────────┬───────────┘
                                │ dependency:               │ dependency:
                                │ AuthContext (RBAC+tenant) │ Session (1/request)
                        ┌───────▼──────────┐       ┌───────▼──────────┐
                        │    services/*    │       │  repositories/*  │
                        │ business rules:  │──────►│  SQL, tenant     │
                        │ extraction,      │       │  scoping, queue  │
                        │ validation,      │       └───────┬──────────┘
                        │ duplicates,      │               │
                        │ approvals, audit │       ┌───────▼──────────┐
                        └───────┬──────────┘       │   models/*       │
                                │                  │  SQLAlchemy ORM  │
              ┌─────────────────┼────────────┐     └───────┬──────────┘
              │                 │            │             │
      ┌───────▼──────┐  ┌───────▼──────┐ ┌───▼──────────┐  │
      │ ai/*         │  │ document_    │ │ workflows/   │  │
      │ prompts,     │  │ processing/* │ │ pipeline.py  │  │
      │ providers,   │  │ pdf, ocr,    │ │ (one doc =   │  │
      │ AIService    │  │ preprocess   │ │  linear flow)│  │
      └───────┬──────┘  └──────────────┘ └───▲──────────┘  │
              │                              │             │
      ┌───────▼──────────────────────────────┴───┐   ┌─────▼────────┐
      │ workers/runner.py  (polls jobs table,    │   │ PostgreSQL   │
      │ claims with SKIP LOCKED, runs pipeline)  │──►│ (SQLite in   │
      └──────────────────────────────────────────┘   │  tests)      │
                                                     └──────────────┘
```

## 2. Package responsibilities

| Package | Responsibility | May depend on |
|---------|----------------|---------------|
| `core/` | config, logging, security (Argon2/JWT), RBAC, deps, storage, exceptions | nothing internal |
| `models/` | SQLAlchemy models + enums (the schema, no business rules) | `core` (nothing really) |
| `schemas/` | Pydantic request/response contracts | `models` (validation only) |
| `repositories/` | SQL, tenant scoping, job queue claiming | `models` |
| `services/` | business rules: extraction persistence, validation engine, duplicates, approvals, audit, dashboard | `repositories`, `models` |
| `ai/` | prompts (versioned), provider abstraction, `AIService` audit wrapper | `core`, `models` |
| `document_processing/` | PDF parsing, OCR, image preprocessing | `core` |
| `workflows/` | `DocumentPipeline` — orchestrates one document end to end | everything above |
| `workers/` | job loop (`run_once`, `drain`), handler registry | `workflows`, `repositories` |
| `api/` | routes + app factory; thin: parse → `AuthContext.require()` → service → serialize | `services`, `schemas`, `core` |
| `evals/`, `tests/` | quality gates (see `docs/EVALUATION.md`) | public interfaces only |

Dependency rule: **arrows point inward** (`api → services → repositories →
models`). `models` never imports services; routes never write SQL.

## 3. Request lifecycle (one upload)

1. `POST /api/v1/documents/upload` → `require(DOCUMENT_WRITE)`.
2. `validate_upload()` — magic bytes, extension, size (rejects before storage).
3. `DocumentService.upload()` — save bytes under `storage/{org}/{uuid}.pdf`,
   insert `documents` row (status `queued`), insert `jobs` row, audit
   `document.uploaded`. One transaction: partial state never persists.
4. Response returns `201` immediately — processing is asynchronous.

## 4. Job queue & worker (no Redis/Celery)

The queue is the `jobs` table:

- **Enqueue:** `JobRepository.enqueue(type, payload, ...)`.
- **Claim:** `SELECT ... FOR UPDATE SKIP LOCKED` on PostgreSQL → multiple
  workers never process the same job; on SQLite (tests/dev) a dialect guard
  falls back to a single-process claim.
- **Retry:** failure → `pending` with linear backoff (`5s·attempts`, cap 60s);
  after `max_attempts` → `dead`. Unknown job type → `dead` immediately
  (retrying can never succeed).
- **Run:** `workers/runner.py` → `DocumentPipeline.run()`.

Trade-off: DB queue is at most ~poll-interval latency and lower throughput than
RabbitMQ/Redis, but requires zero extra infrastructure on this machine and
survives restarts with the data. The `JobRepository` interface is the seam to
swap in a real broker later.

## 5. Document pipeline (`workflows/pipeline.py`)

```
read file → parse (pypdf) ──needs text?──► OCR (images / embedded page images)
   → save document_pages (text, method, char_count)
   → AIService.classify  → documents.document_type
   → not invoice-like?   → needs_review (human decides; no invented data)
   → AIService.extract_invoice → invoices + invoice_line_items
                             → extracted_fields (value/confidence/evidence)
   → ValidationEngine.validate_invoice (deterministic rules)
   → DuplicateService.check (sha256 → invoice number → supplier+total)
   → blocking issues? needs_review : extracted
```

Every step updates document status; any exception → `failed` with a truncated
user-visible reason and the job retry policy decides what happens next.

## 6. AI layer (`ai/`)

- **Prompts** are module constants with explicit versions
  (`CLASSIFICATION_PROMPT_VERSION`, `EXTRACTION_PROMPT_VERSION`); the version is
  stored on every `ai_executions` row so metrics can be correlated with prompt
  changes.
- **Providers** implement `AIProvider.generate_structured(system, user, schema)`
  → `mock` (offline/deterministic), `openai` (chat-completions compatible),
  `gemini` (REST, no SDK). Factory: `ai/providers.get_provider()`.
- **Structured output:** responses are validated by Pydantic (`ai/schemas.py`)
  *before* persistence — nothing outside the schema can enter the database.
- **Gemini schema adaptation** (`ai/providers/gemini.py`): Google's
  `responseSchema` rejects `$ref`/`$defs`, union types and
  `additionalProperties`, treats unlisted properties as *skippable*, and
  forbids `null` unless flagged — so references are inlined, unions are
  flattened into `type + nullable: true`, every object declares all its keys
  in `required`, and blank strings are coerced to `None` at the schema layer
  (`""` can never reach the database). Details in `docs/EVALUATION.md` §5.
- **Evidence & confidence:** `field_confidence` / `field_evidence` land in
  `extracted_fields` per field, not one number for the whole document.
- **Audit:** `AIService` wraps every call in an `ai_executions` row
  (provider, model, operation, prompt_version, status, latency, error).
- **Never the LLM:** validation arithmetic/format rules live in
  `services/validation_engine.py` and are pure functions.

## 7. Data model

See `docs/PRD.md` §9 for the ERD. Key decisions:

- **UUID string PKs** generated in Python → identical on PostgreSQL/SQLite.
- **Money:** `Numeric(18,2)` / `Decimal` everywhere; `Numeric(9,4)` for rates.
- **Enums:** application-level `StrEnum` + `String(32)` columns (no native PG
  enums → no enum-migration pain, same CHECK semantics in tests).
- **Tenant scoping:** every tenant table has `organization_id` and every
  repository query filters by it; routes resolve the active organization from
  `X-Organization-Id` (validated against memberships).
- **Append-only:** `audit_logs` and `ai_executions` have no update endpoints.

## 8. Security architecture

| Layer | Mechanism |
|-------|-----------|
| Transport/auth | JWT HS256 access (30 min) + refresh (14 d), `type` claim prevents token confusion |
| Passwords | Argon2id (`argon2-cffi`), per-hash salt, rehash-on-login hook |
| Authorization | RBAC matrix (`core/rbac.py`) checked via `AuthContext.require()` on every route |
| Tenant boundary | repository-level `organization_id` filter + membership-validated org header |
| Uploads | magic-byte sniffing, extension allow-list, size cap, generated storage keys, traversal-safe path resolution |
| LLM input | document text wrapped between BEGIN/END DOCUMENT TEXT markers and labelled untrusted; injection eval case |
| Secrets | environment only; `.env` gitignored |
| Errors | uniform envelope, no stack traces or SQL in responses |

## 9. Configuration

`core/config.py` (pydantic-settings, `.env` supported): database URL, JWT
lifetimes, storage root, upload cap, `AI_PROVIDER`/model/keys, worker poll
interval & attempts, CORS. Tests override via environment before import.

## 10. Testing strategy

| Layer | What it proves | Location |
|-------|----------------|----------|
| Unit | security, RBAC matrix, validation rules, storage safety | `tests/unit/` |
| API | endpoints, auth, RBAC, tenant isolation, error contract | `tests/api/` |
| Integration | upload → worker → extraction → validation → duplicate → approval | `tests/integration/` |
| Evaluation | AI quality vs independent ground truth + thresholds | `tests/evaluation/`, `evals/` |

Tests run on SQLite (`aiosqlite`, NullPool) so the suite needs no services; the
production URL is PostgreSQL.

## 11. Technology stack

| Concern | Choice | Why |
|---------|--------|-----|
| Web | FastAPI + Uvicorn | async, Pydantic-native, OpenAPI |
| ORM | SQLAlchemy 2.x (async) | typed `Mapped[]`, asyncpg/aiosqlite |
| DB | PostgreSQL 18 (prod) / SQLite (tests) | JSON/`SKIP LOCKED` in prod, zero-dep tests |
| Migrations | Alembic (async env) | diff-based, `DOCFLOW_DATABASE_URL` override |
| Queue | DB table + `SKIP LOCKED` | no Redis on this machine; swappable seam |
| Passwords | argon2-cffi | memory-hard, current best practice |
| Tokens | PyJWT | small, explicit claims |
| PDF | pypdf | text layer + embedded image extraction |
| OCR | pytesseract (optional) | typed unavailable-error when missing |
| AI | provider abstraction: mock/openai/gemini | offline dev, vendor-neutral |
| Lint/tests | ruff, pytest + pytest-asyncio (auto) | fast feedback |
