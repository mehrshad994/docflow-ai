# DocFlow AI — Product Requirements Document (PRD)

**Version:** 0.1 (MVP) · **Status:** Phase 0 deliverable · **Last updated:** 2026-12-16

---

## 1. Problem Statement

Finance teams receive invoices and financial documents as PDFs and images from
many suppliers, in many layouts. Today a human opens each file, reads the
values, retypes them into an ERP, checks the arithmetic, hunts for duplicates
and then approves or rejects the document.

This is slow, expensive and error-prone: a mistyped total is only caught (if at
all) downstream, duplicate payments slip through, and no one can answer "where
is invoice X right now?".

**DocFlow AI** turns that manual workflow into an auditable pipeline:

> upload → extract (AI) → validate (rules) → detect duplicates → human review → approved / rejected

The system never trusts the model blindly: every extracted value carries a
confidence and an evidence snippet, every document carries deterministic
validation findings, and a human always makes the final decision.

## 2. Goals (MVP)

| # | Goal | Success signal |
|---|------|----------------|
| G1 | Upload a PDF invoice and get structured fields back without retyping | Pipeline ends in `extracted`/`needs_review` with field rows |
| G2 | Never present an arithmetic or format error as "valid" | Rule engine flags 100% of seeded bad documents (eval dataset) |
| G3 | Never let one tenant see another tenant's data | Cross-tenant API tests return 404, not 200 |
| G4 | Only the right role can approve money-affecting decisions | RBAC matrix enforced server-side, tested |
| G5 | Every change is traceable | Audit log rows for upload/edit/approve/reject |
| G6 | AI quality is measurable, not vibes | Eval dataset + published thresholds, run in CI |

## 3. Non-Goals (MVP)

- Frontend UI (Phase 8) — the API is the product for now.
- Purchase-order matching (Phase 5), AI assistant (Phase 7).
- Real ERP connectors; document signing; multi-currency FX conversion.
- Training or fine-tuning models — we orchestrate and evaluate, not train.
- Persian/RTL OCR — OCR targets international documents (user decision).

## 4. Users & Roles

| Role | Can do | Cannot do |
|------|--------|-----------|
| **Owner** | everything | — |
| **Admin** | everything | — |
| **Finance Manager** | upload, edit, approve, manage members | organization settings |
| **Accountant** | upload, edit fields, read audit | approve (cannot approve own work) |
| **Reviewer** | read, edit fields, approve/reject | upload or delete |
| **Viewer** | read only | anything that changes state |

Permissions live in `core/rbac.py` and are enforced server-side on every route
(`AuthContext.require(...)`). Hiding a button in a future UI is never treated
as authorization.

## 5. Use Cases

1. **UC-1 Upload & extract** — Accountant uploads an invoice PDF; the worker
   classifies it, extracts fields with confidence + evidence, runs validation
   and duplicate detection; the document lands in `extracted` or `needs_review`.
2. **UC-2 Review & decide** — Reviewer opens a `needs_review` document, reads
   validation findings and evidence, fixes a wrong field (manual edits are
   flagged), then approves or rejects with a comment.
3. **UC-3 Duplicate protection** — Identical re-upload of a processed invoice
   is flagged `exact_duplicate`; same invoice number / same supplier+total is
   flagged `possible_duplicate`; both block silent approval.
4. **UC-4 Retry** — A failed document (provider outage, OCR missing) can be
   requeued; jobs retry with backoff and die permanently after max attempts.
5. **UC-5 Audit** — Owner asks "who changed the total on invoice X and when?"
   → `GET /documents/{id}/audit`.
6. **UC-6 Observe** — Manager opens the dashboard: documents by status, queue
   depth, AI cost/latency from `ai_executions`.

## 6. MVP Workflow & Document State Machine

```
uploaded → queued → processing ─┬→ extracted   (clean: rules all pass)
                                ├→ needs_review (any failed/missing check,
                                │                duplicate hit, or non-invoice)
                                └→ failed       (unreadable, no text, provider down)

extracted / needs_review → approved | rejected | needs_correction
failed → queued (manual retry)
```

**Happy path:** `uploaded → queued → processing → extracted → approved`

## 7. Functional Requirements

| ID | Requirement | Notes |
|----|-------------|-------|
| FR-1 | Register = create user + organization + owner membership | one organization per signup (MVP) |
| FR-2 | Login/refresh issue JWT access + refresh tokens | Argon2id password hashes |
| FR-3 | Upload accepts only real PDF/PNG/JPEG by magic bytes, size-limited | stored under a generated key, never the user filename |
| FR-4 | Every upload enqueues a `process_document` job | queue is DB-backed (`FOR UPDATE SKIP LOCKED` on PG) |
| FR-5 | Classification returns one of 7 document types + confidence + reason | prompt versioned (`v1`) |
| FR-6 | Invoice extraction returns 12 header fields + supplier + line items | absent data ⇒ `null`, never invented |
| FR-7 | Validation = 100% deterministic rules, **never** the LLM | required fields, dates, ISO currency, line math, subtotal, tax, total, non-negative |
| FR-8 | Duplicate detection: sha256 exact, invoice-number, supplier+total | level stored as `exact/possible/none` |
| FR-9 | Field edits by hand set `is_manual_edit` and are audited | re-validation runs after edits |
| FR-10 | Approve / reject / request-correction with comment + history | RBAC: `approval:decide` |
| FR-11 | Audit log for upload, edit, approve, reject, delete | append-only |
| FR-12 | Dashboard aggregates statuses, queue, AI executions | read-only |
| FR-13 | All list endpoints are tenant-scoped and paginated | `X-Organization-Id` selects the active org membership |

## 8. Error Behavior (contract)

Errors are always `{"error": {"code": "...", "message": "...", "details": {...}}}`:

| Situation | HTTP | `code` |
|-----------|------|--------|
| Bad credentials / expired token | 401 | `unauthorized` |
| Valid user, insufficient permission | 403 | `forbidden` |
| Unknown document / other tenant's document | 404 | `not_found` |
| Duplicate email, conflicting state (approve an unprocessed doc) | 409 | `conflict` |
| Non-PDF content, disguised file, wrong extension | 415 | `unsupported_media_type` |
| File over `MAX_UPLOAD_MB` | 413 | `file_too_large` |
| Validation failure on input body | 422 | `validation_error` |
| Unexpected server error | 500 | `internal_error` |

Rules: a 404 for another tenant's document must be indistinguishable from a
real 404 (no existence leak); a failed request never persists partial state
(session rolls back).

## 9. Data Model (ERD)

```
organizations ─┬─< users >─< organization_memberships >─ role
               ├─< documents ─┬─< document_pages
               │              ├─< extracted_fields      (value, confidence, evidence, manual?)
               │              ├─< validation_results    (type, status, expected, actual)
               │              ├─< approvals             (decision history)
               │              └─< audit_logs
               ├─< suppliers ─< invoices ─< invoice_line_items
               ├─< ai_executions (provider, model, prompt_version, tokens, latency)
               └─< jobs        (queue: type, status, attempts, run_at, locked_by)
```

- All PKs are 36-char UUID strings generated in Python (portable PG/SQLite).
- Money is `Numeric(18,2)` / `Decimal` end to end — floats never touch money.
- Enums are VARCHAR + application-level `StrEnum` (identical on PG and SQLite).

## 10. AI Provider & OCR Decisions

- **Providers:** abstraction with three implementations — `mock` (default,
  offline, deterministic), `openai` (any OpenAI-compatible endpoint), `gemini`
  (REST). Selected by `AI_PROVIDER`; no code changes to switch.
- **Structured output:** every provider response is validated against
  `ai/schemas.py` Pydantic models before it can reach the database.
- **OCR:** pypdf for text-layer PDFs; embedded page images + optional
  Tesseract (`pytesseract`) for scans. Tesseract absent ⇒ typed
  `OCREngineUnavailable` error, document fails with a clear reason (no silent
  empty extraction).
- **No fake completion:** if text cannot be extracted the document is `failed`,
  never `extracted` with zero fields.

## 11. Evaluation Strategy

- Independent dataset: `evals/datasets/invoices.jsonl` (14 documents:
  clean, arithmetic errors, missing data, format errors, prompt injection,
  non-invoice docs) with hand-written ground truth in `evals/expected/`.
- Metrics: classification accuracy, extraction micro P/R/F1 (including
  "must stay null" fields), line-item row F1, validation-finding accuracy.
- Thresholds published in `docs/EVALUATION.md`; `tests/evaluation/` fails the
  build if the baseline regresses. No AI capability ships without passing it.

## 12. Security Requirements

- Argon2id password hashing; JWT HS256 with `type` claim (access ≠ refresh).
- Tenant isolation at repository level: every query carries `organization_id`.
- RBAC server-side on every mutating route.
- Upload validation: extension + magic bytes + size, path-traversal-safe storage.
- Secrets only via environment (`.env` is gitignored; `.env.example` documents).
- Prompt injection: document text is wrapped as untrusted data in prompts and
  an eval case proves embedded instructions do not change results.
- Audit log is append-only (no update/delete endpoints).

## 13. Open Questions / Later Phases

- Multi-organization membership switching (MVP: one org per user).
- Cost tracking per document beyond `ai_executions` latency/tokens.
- Real-provider eval baselines (needs API keys — see `docs/EVALUATION.md`).
- OCR quality metrics once Tesseract is installed.
