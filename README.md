# DocFlow AI

[![CI](https://github.com/mehrshad994/docflow-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/mehrshad994/docflow-ai/actions/workflows/ci.yml)

**AI-powered document intelligence & financial workflow automation** — upload an invoice, get structured data back with evidence and confidence, deterministic validation, duplicate detection and a human approval trail.

> Status: **MVP (Phase 0–8 complete)** — backend, pipeline, evaluation
> baseline, tests and the production frontend are running. Deployment is a
> later phase (see [Roadmap](#roadmap)).

---

## Table of contents

1. [Project Overview](#project-overview)
2. [Problem Statement](#problem-statement)
3. [Key Features](#key-features)
4. [Architecture Diagram](#architecture-diagram)
5. [Technology Stack](#technology-stack)
6. [Screenshots](#screenshots)
7. [Demo Video](#demo-video)
8. [Installation](#installation)
9. [Environment Setup](#environment-setup)
10. [Database Setup](#database-setup)
11. [Running the Application](#running-the-application)
12. [Running Tests](#running-tests)
13. [AI Evaluation](#ai-evaluation)
14. [API Documentation](#api-documentation)
15. [Security Notes](#security-notes)
16. [Roadmap](#roadmap)

---

## Project Overview

DocFlow AI is a multi-tenant SaaS backend that turns unstructured financial
documents (PDF invoices today) into validated, auditable, approval-ready data.

One document follows one auditable path:

```
upload → queue → parse/OCR → classify (AI) → extract fields (AI)
       → validate (rules, never AI) → duplicate check → human review → approved / rejected
```

The AI proposes; deterministic rules and humans dispose. Every field carries a
confidence and an evidence snippet, every decision carries an audit row.

- Full PRD: [`docs/PRD.md`](docs/PRD.md)
- Architecture: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- API spec: [`docs/API.md`](docs/API.md)
- Evaluation: [`docs/EVALUATION.md`](docs/EVALUATION.md)

## Problem Statement

Finance teams retype invoice values from PDFs into ERPs by hand. It is slow,
mistyped totals surface late (or never), duplicate payments slip through, and
"where is invoice X?" has no answer. DocFlow AI automates extraction and
checks while keeping a human accountable for the final decision — with a full
audit trail for compliance.

## Key Features

- **Auth & multi-tenancy** — register creates user + organization + owner;
  JWT access/refresh, Argon2id passwords; every query is tenant-scoped.
- **RBAC** — 6 roles (owner, admin, finance manager, accountant, reviewer,
  viewer) × 8 permissions, enforced server-side on every route.
- **Document upload** — magic-byte validated PDF/PNG/JPEG, size cap,
  path-traversal-safe local storage under generated keys.
- **Async job queue** — DB-backed (`FOR UPDATE SKIP LOCKED`), retries with
  backoff, permanent `dead` state for unrecoverable jobs. No Redis required.
- **Document intelligence** — pypdf text extraction, OCR hook for scans
  (Tesseract optional, typed error when absent), page-level text storage.
- **AI classification & extraction** — versioned prompts, provider abstraction
  (`mock` / `openai` / `gemini`), Pydantic-validated structured output,
  per-field confidence + evidence, every call logged in `ai_executions`.
- **Deterministic validation engine** — required fields, date formats, ISO
  currency, line-item math, subtotal, tax, total, non-negativity. Pure rules,
  100% independent of the LLM.
- **Duplicate detection** — sha256 exact match, invoice-number match,
  supplier+total near match, each with a stored level and reason.
- **Human review** — approve / reject / request-correction with comments,
  decision history, manual field edits flagged and re-validated.
- **Audit log** — append-only trail for upload, edit, approve, reject, delete.
- **Dashboard** — status counts, queue depth, AI execution stats.
- **Evaluation** — 14-document dataset with hand-written ground truth and
  published quality thresholds, run as tests (see [AI Evaluation](#ai-evaluation)).

## Architecture Diagram

```
   Browser ──► React SPA (frontend/dist, served by FastAPI)
   │            login · dashboard · documents · extraction · approvals
   │            fetch wrapper: JWT refresh, X-Organization-Id, toasts
   ▼ HTTP (JSON, money as strings)
                        ┌──────────────────────────────────────────────┐
                        │                 FastAPI app                  │
   HTTP client ───────► │  api/routes/*   (auth, documents, extraction, │
                        │                 validation, approvals,        │
                        │                 organizations, dashboard)     │
                        │  + SPA fallback (registered last)            │
                        └───────┬──────────────────────────┬───────────┘
                                │ AuthContext               │ Session
                                │ (RBAC + tenant)           │ (1/request)
                        ┌───────▼──────────┐       ┌───────▼──────────┐
                        │    services/*    │       │  repositories/*  │
                        │ extraction,      │──────►│  tenant scoping, │
                        │ validation,      │       │  job queue       │
                        │ duplicates,      │       └───────┬──────────┘
                        │ approvals, audit │       ┌───────▼──────────┐
                        └───────┬──────────┘       │   models/* (ORM) │
              ┌─────────────────┼────────────┐     └───────┬──────────┘
      ┌───────▼──────┐  ┌───────▼──────┐ ┌───▼──────────┐  │
      │ ai/*         │  │ document_    │ │ workflows/   │  │
      │ prompts,     │  │ processing/* │ │ pipeline.py  │  │
      │ providers,   │  │ pdf · ocr ·  │ └───▲──────────┘  │
      │ AIService    │  │ preprocess   │     │             │
      └───────┬──────┘  └──────────────┘ ┌───┴──────────┐  │
              │                          │ workers/     │  │
              │                          │ job runner   │  │
              │                          └───▲──────────┘  │
      ┌───────▼──────────────────────────────┴───┐   ┌─────▼────────┐
      │        PostgreSQL (prod) / SQLite (tests)│◄──│  jobs table  │
      └──────────────────────────────────────────┘   └──────────────┘
```

Design rules: dependencies point inward (`api → services → repositories →
models`), business rules never live in routes, and the LLM never performs
arithmetic validation. Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Technology Stack

| Concern | Choice |
|---------|--------|
| Language / runtime | Python 3.11+ (developed on 3.15) |
| Web framework | FastAPI + Uvicorn |
| Database | PostgreSQL 18 (production) · SQLite (tests) |
| ORM / migrations | SQLAlchemy 2.x (async) · Alembic |
| Queue | DB table + `FOR UPDATE SKIP LOCKED` (no Redis) |
| Auth | PyJWT (HS256) · argon2-cffi (Argon2id) |
| PDF / OCR | pypdf · Pillow · pytesseract (optional) |
| AI providers | `mock` (offline default) · `openai`-compatible · `gemini` REST |
| HTTP client | httpx |
| Frontend | React 19 · React Router 7 · Vite 6 (JSX, hand-written CSS) |
| Lint / tests | ruff · pytest + pytest-asyncio |

## Screenshots

The interface is a dark "Obsidian & Gold" design — every screen below is the
real application talking to the real API (no mockups).

**Sign in** — split-screen brand panel and glass form:

![Sign in](docs/screenshots/login.jpg)

**Dashboard** — workspace KPIs, pipeline breakdown and recent documents,
live-polled while jobs are running:

![Dashboard](docs/screenshots/dashboard.jpg)

**Documents** — filters by status/type, full-text search and pagination:

![Documents](docs/screenshots/documents.jpg)

**Extraction** — invoice values, per-field confidence, evidence snippets and
inline correction (validation re-runs automatically):

![Extraction](docs/screenshots/extraction.jpg)

**Validation** — the deterministic rule engine with expected vs actual values:

![Validation](docs/screenshots/validation.jpg)

**Duplicate detection** — byte-level match flagged before anything is paid
twice, with a link to the matched document:

![Duplicate detection](docs/screenshots/duplicate.jpg)

**Members** — roles and workspace administration:

![Members](docs/screenshots/members.jpg)

## Demo Video

A demo walkthrough was recorded for private review (login → upload → OCR →
extraction with confidence/evidence → validation → approvals). It is not
published; to see the product live, run it locally per
[Installation](#installation) or explore the API via Swagger at `/docs`.

## Installation

Prerequisites: **Python 3.11+**, **Node 18+** (for the frontend),**PostgreSQL 12+** (optional for a quick
first run — see [Database Setup](#database-setup)), no Docker/Redis needed.
**Tesseract OCR** is optional and only needed for scanned/image documents
(Windows: `winget install UB-Mannheim.TesseractOCR` — digital PDFs work
without it).

```powershell
# from the repository root (PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# frontend dependencies
cd frontend
npm install
cd ..
```

Linux/macOS: `source .venv/bin/activate` instead.

## Environment Setup

```powershell
Copy-Item .env.example .env
# then edit .env — at minimum generate a real SECRET_KEY:
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Key variables (full list in [`.env.example`](.env.example)):

| Variable | Default | Meaning |
|----------|---------|---------|
| `DATABASE_URL` | `postgresql+asyncpg://docflow:docflow@localhost:5432/docflow` | async SQLAlchemy URL |
| `SECRET_KEY` | *(must change)* | JWT signing key — never commit a real one |
| `AI_PROVIDER` | `mock` | `mock` \| `openai` \| `gemini` |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | empty | only needed for real providers |
| `AI_MODEL` | `gemini-3.5-flash-lite` | model id for the selected provider |
| `TESSERACT_CMD` | empty | Tesseract binary path when it is not on PATH (OCR) |
| `MAX_UPLOAD_MB` | `20` | upload size cap |
| `STORAGE_ROOT` | `./storage` | uploaded files (gitignored) |
| `JOB_MAX_ATTEMPTS` | `3` | queue retries before `dead` |

Tests never read your `.env`: `tests/conftest.py` forces
`AI_PROVIDER=mock`, an isolated storage dir and a SQLite database.

## Database Setup

**Option A — PostgreSQL (production parity):**

```powershell
# create a role + database (psql as your superuser)
psql -U postgres -c "CREATE ROLE docflow LOGIN PASSWORD 'docflow';"
psql -U postgres -c "CREATE DATABASE docflow OWNER docflow;"
# apply migrations
$env:DOCFLOW_DATABASE_URL = "postgresql+asyncpg://docflow:docflow@localhost:5432/docflow"
python -m alembic upgrade head
```

**Option B — SQLite (fastest first run):**

```powershell
$env:DATABASE_URL = "sqlite+aiosqlite:///./docflow.db"
python -m alembic upgrade head
```

`migrations/env.py` reads `DOCFLOW_DATABASE_URL` first, then `DATABASE_URL`
from settings. Useful commands: `python -m alembic current`,
`python -m alembic check` (schema drift), `python -m alembic downgrade base`.

## Running the Application

Three processes in development — API, worker and the Vite dev server:

```powershell
# terminal 1: API
python -m uvicorn api.app:app --reload --port 8000

# terminal 2: worker (processes the job queue)
python -m workers

# terminal 3: frontend dev server (hot reload, proxies /api → :8000)
cd frontend
npm run dev          # http://localhost:5173
```

- Swagger UI: <http://localhost:8000/docs>
- Health check: <http://localhost:8000/health>
- Sample documents to try (in [`docs/samples/`](docs/samples/)):
  - `demo-invoice.pdf` — generated digital PDF, read through its text layer.
  - `scanned-invoice.pdf` — image-only PDF with **no** text layer; exercises
    the OCR path (regenerate with `python -m scripts.make_scanned_sample`).
  - `real-digital-invoice.pdf` — real-world-style invoice with a text layer
    (fictional "SPECIMEN" data, CC0, from
    [filedone.ai](https://filedone.ai/sample-files)).
  - `real-scanned-invoice.pdf` — the same invoice as an image-only scan
    (CC0, same source): compare the OCR result against the digital one.
  - `real-scan-invoice.pdf` — a realistic 2-page scan with stamps, handwritten
    notes and 18 line items running across pages (fictional data, from
    [Parseur](https://parseur.com/blog/sample-pdf-invoice)); the hardest OCR
    case in the set.
- Worker also has an ad-hoc harness: `python scripts/pipeline_harness.py`
  (runs one invoice through the whole pipeline without HTTP).
- Postgres end-to-end check (after migrations): `python scripts/pg_smoke.py`
  — registers a tenant, uploads invoices, drains the worker over the real
  `FOR UPDATE SKIP LOCKED` queue and asserts extraction, validation and both
  duplicate rules. Exit 0 = healthy; safe to re-run.

### Production build (single process)

```powershell
cd frontend
npm run build        # emits frontend/dist
cd ..

# FastAPI serves the built SPA from frontend/dist automatically
python -m uvicorn api.app:app --port 8000
```

The SPA fallback route is registered **last**, so `/api/v1/*`, `/docs`,
`/openapi.json` and `/health` are always answered by the API; every other
path returns `index.html` (client-side routing) with a path-traversal guard.
If `frontend/dist` is missing the API runs in API-only mode.

## Running Tests

```powershell
python -m pytest -q          # 69 tests: unit + api + integration + evaluation
python -m ruff check .       # lint (must be clean)
```

What the suite proves: password/JWT behaviour, RBAC matrix, storage
path-traversal safety, upload validation, tenant isolation (cross-tenant 404s),
the full upload → worker → extraction → validation → duplicate → approval flow,
job retry/dead-letter behaviour, and the AI evaluation thresholds. Tests need
no network, no API keys and no PostgreSQL.

## AI Evaluation

```powershell
python scripts/run_evals.py --provider mock     # offline baseline (no key)
$env:AI_PROVIDER="gemini"; $env:GEMINI_API_KEY="..."   # real-provider gate
python scripts/run_evals.py
python -m pytest tests/evaluation -q            # same gate inside the suite
```

Baselines over 14 documents with hand-written ground truth — clean invoices,
arithmetic errors, missing data, format errors, a prompt-injection attempt and
non-invoice documents:

| Provider | Model | Result |
|----------|-------|--------|
| offline `mock` (2026-12-16) | `mock-1` | classification **1.00**, extraction micro-F1 **1.00**, line-item F1 **1.00**, validation **1.00** |
| `gemini` (2026-12-17, ×2 runs) | `gemini-3.5-flash-lite` | classification **1.00**, extraction micro-F1 **1.00**, line-item F1 **1.00**, validation **1.00** — **PASS** |

Thresholds (build fails below): classification ≥ 0.95, extraction micro-F1 ≥
0.95, line-item F1 ≥ 0.95, validation accuracy ≥ 0.95. CI runs the offline
mock so the gate needs no secrets; the real-provider run is documented in
[`docs/EVALUATION.md`](docs/EVALUATION.md) together with the integration
issues the first real runs exposed (`responseSchema` compatibility,
nullability, required keys, prompt versions v2/v4).

## API Documentation

- Spec: [`docs/API.md`](docs/API.md)
- Live: `/docs` (Swagger UI) and `/openapi.json` while the server runs

Quick tour:

```powershell
# register → returns access_token
curl -X POST localhost:8000/api/v1/auth/register -H "Content-Type: application/json" `
  -d '{"email":"owner@acme.com","password":"secret-pass1","full_name":"Owner","organization_name":"Acme"}'

# upload an invoice
curl -X POST localhost:8000/api/v1/documents/upload `
  -H "Authorization: Bearer $ACCESS" -F "file=@invoice.pdf"

# after the worker picks it up
curl localhost:8000/api/v1/documents/$ID/extraction -H "Authorization: Bearer $ACCESS"
curl localhost:8000/api/v1/documents/$ID/validation -H "Authorization: Bearer $ACCESS"
```

## Security Notes

- **Passwords:** Argon2id (memory-hard, per-hash salt).
- **Tokens:** HS256 JWT with a `type` claim — refresh tokens cannot be used
  as access tokens; exp/tamper checked.
- **Tenant isolation:** every repository query filters `organization_id`;
  another tenant's document returns `404`, indistinguishable from missing.
- **RBAC:** 8 permissions × 6 roles checked server-side on every route
  (`core/rbac.py`); viewers cannot upload, accountants cannot approve.
- **Uploads:** magic-byte sniffing (a `.pdf` that is HTML is rejected with
  415), extension allow-list, size cap (413), files stored under generated
  keys with path-traversal-safe resolution — the user filename never touches
  the filesystem path.
- **Prompt injection:** document text is wrapped as untrusted data in prompts;
  eval case `inv-prompt-injection` proves embedded instructions don't change
  results.
- **Secrets:** only via environment; `.env` is gitignored, `.env.example`
  documents every key.
- **Audit:** append-only `audit_logs` — no update/delete endpoints exist.
- **Money:** `Decimal`/`Numeric(18,2)` end to end — no floats.

## Roadmap

| Phase | Status |
|-------|--------|
| 0 · Product discovery & technical design | ✅ [`docs/PRD.md`](docs/PRD.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/API.md`](docs/API.md) |
| 1 · Backend foundation (auth, RBAC, tenancy, config) | ✅ |
| 2 · Document management (upload, queue, worker, storage) | ✅ |
| 3 · Document intelligence (parse, OCR hook, classify, extract) | ✅ OCR verified end to end (Tesseract 5.4 + `docs/samples/scanned-invoice.pdf`) |
| 4 · Validation engine + duplicate detection | ✅ |
| 5 · Purchase-order matching | ⬜ |
| 6 · Human review & approval | ✅ (MVP subset) |
| 7 · AI agent & assistant | ⬜ |
| 8 · Frontend (React SPA, dark theme) | ✅ served by FastAPI from `frontend/dist` |
| 9 · Production engineering (Docker, CI, observability) | ✅ CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml): ruff · pytest · eval gate) · ⬜ Docker, observability |
| 10 · Evaluation & QA | ✅ baselines ([`docs/EVALUATION.md`](docs/EVALUATION.md)): offline **and** real Gemini · ⬜ OpenAI baseline, OCR metrics |
| 11 · Deployment & GitHub release | 🟡 repo + commits ready · ⬜ push to GitHub, deploy |
