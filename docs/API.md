# DocFlow AI — API Specification

**Base URL:** `/api/v1` · **Format:** JSON (UTF-8) · **Auth:** `Authorization: Bearer <access_token>`

Interactive docs while the server runs: `GET /docs` (Swagger UI), `GET /openapi.json`.

---

## 1. Conventions

### Authentication

| Endpoint | Body | Result |
|----------|------|--------|
| `POST /auth/register` | `{email, password, full_name, organization_name}` | `201` + tokens (creates user, organization, owner membership) |
| `POST /auth/login` | `{email, password}` | `200` + tokens |
| `POST /auth/refresh` | `{refresh_token}` | `200` + new access token |
| `GET /auth/me` | — | current user + role + permissions + `organization_id` |

Token payload: `sub` (user id), `org` (active organization), `type`
(`access`|`refresh`), `exp`. Access tokens live 30 minutes, refresh 14 days.

### Organization selection

Requests may send `X-Organization-Id: <org uuid>` to act inside a specific
organization the user is a member of. Without it, the user's default (first)
membership is used. The header is validated against memberships — an id the
user does not belong to yields `403`.

### Error envelope

```json
{"error": {"code": "forbidden", "message": "You do not have permission to do that.", "details": {}}}
```

Codes: `unauthorized` 401 · `forbidden` 403 · `not_found` 404 · `conflict` 409 ·
`file_too_large` 413 · `unsupported_media_type` 415 · `validation_error` 422 ·
`internal_error` 500. Another tenant's document returns the same `not_found`
as a missing one (no existence leak).

### Pagination

List endpoints accept `?page=1&page_size=25` and return
`{items: [...], total, page, page_size}`.

## 2. Endpoints

### Authentication — `/auth`

| Method | Path | Permission | Description |
|--------|------|------------|-------------|
| POST | `/auth/register` | public | Create user + organization + owner |
| POST | `/auth/login` | public | Get access + refresh tokens |
| POST | `/auth/refresh` | public | Rotate access token |
| GET | `/auth/me` | authenticated | Profile, role, permissions |

### Organizations — `/organizations`

| Method | Path | Permission | Description |
|--------|------|------------|-------------|
| GET | `/organizations` | authenticated | Organizations the user belongs to |
| POST | `/organizations` | authenticated | Create an additional organization (creator = owner) |
| GET | `/organizations/members` | `member:manage` | List members and roles |
| POST | `/organizations/members` | `member:manage` | Invite existing user by email with a role |
| PATCH | `/organizations/members/{user_id}` | `member:manage` | Change a member's role |

Rules enforced server side: only an owner may change another owner's role, and
**an organization can never lose its last owner** — demoting the final owner
(including yourself) returns `403`, because that would strip `member:manage`
from everyone and lock the members page.

### Documents — `/documents`

| Method | Path | Permission | Description |
|--------|------|------------|-------------|
| POST | `/documents/upload` | `document:write` | Upload PDF/PNG/JPEG → `201`, status `queued`, job enqueued |
| GET | `/documents` | `document:read` | List with `?status=&type=&search=&page=` |
| GET | `/documents/{id}` | `document:read` | Full document incl. pages, extraction, validation |
| GET | `/documents/{id}/file` | `document:read` | Original bytes (for download/preview) |
| GET | `/documents/{id}/status` | `document:read` | Lightweight `{processing_status, processing_error}` |
| POST | `/documents/{id}/retry` | `document:write` | Requeue a `failed` document → `200` |
| DELETE | `/documents/{id}` | `document:delete` | Delete document + file + child rows |
| GET | `/documents/{id}/audit` | `audit:read` | Append-only audit trail |

### Extraction — `/documents/{id}/extraction`

| Method | Path | Permission | Description |
|--------|------|------------|-------------|
| GET | `/documents/{id}/extraction` | `document:read` | Invoice, line items, per-field value/confidence/evidence, overall confidence |
| PATCH | `/documents/{id}/extraction/fields/{field_name}` | `extraction:edit` | Manual correction `{value}` → sets `is_manual_edit`, audits, re-validates |

### Validation — `/documents/{id}`

| Method | Path | Permission | Description |
|--------|------|------------|-------------|
| GET | `/documents/{id}/validation` | `document:read` | All checks with `status/expected/actual/message`, counts, `is_valid` |
| GET | `/documents/{id}/duplicates` | `document:read` | `{duplicate_level, matched_document_id, reason}` |

### Approvals — `/documents/{id}`

| Method | Path | Permission | Description |
|--------|------|------------|-------------|
| GET | `/documents/{id}/approvals` | `document:read` | Decision history |
| POST | `/documents/{id}/approval` | `approval:decide` | `{status: approved\|rejected\|needs_correction, comment}` → `200`; `409` if the document is not reviewable yet |

### Dashboard

| Method | Path | Permission | Description |
|--------|------|------------|-------------|
| GET | `/dashboard` | `document:read` | Counts by status/type, queue depth, AI execution stats |
| GET | `/approvals/pending` | `document:read` | Documents waiting for a decision |

## 3. Example session

```bash
# 1. register
curl -X POST localhost:8000/api/v1/auth/register -H "Content-Type: application/json" \
  -d '{"email":"owner@acme.com","password":"secret-pass1","full_name":"Owner","organization_name":"Acme"}'

# 2. upload
curl -X POST localhost:8000/api/v1/documents/upload \
  -H "Authorization: Bearer $ACCESS" -F "file=@invoice.pdf"

# 3. wait for the worker, then read the result
curl localhost:8000/api/v1/documents/$ID/extraction -H "Authorization: Bearer $ACCESS"
curl localhost:8000/api/v1/documents/$ID/validation -H "Authorization: Bearer $ACCESS"

# 4. decide
curl -X POST localhost:8000/api/v1/documents/$ID/approval \
  -H "Authorization: Bearer $ACCESS" -H "Content-Type: application/json" \
  -d '{"status":"approved","comment":"Matches the PO"}'
```

## 4. Resource shapes (abridged)

```jsonc
// DocumentOut
{"id": "...", "original_filename": "invoice.pdf", "mime_type": "application/pdf",
 "file_size": 12345, "sha256_hash": "...", "document_type": "purchase_invoice",
 "processing_status": "extracted", "processing_error": null, "page_count": 1,
 "created_at": "2026-12-16T12:00:00Z"}

// ExtractionOut
{"document_id": "...", "extraction_confidence": 0.9,
 "invoice": {"invoice_number": "INV-2026-001", "issue_date": "2026-12-10",
   "currency": "EUR", "subtotal": "1000.00", "total": "1130.50",
   "supplier": {"name": "Example Supplier GmbH"}, "line_items": [...]},
 "fields": [{"field_name": "total", "field_value": "1130.50",
             "confidence": 0.9, "evidence_text": "Total: 1130.50",
             "evidence_page": 1, "validation_status": "passed",
             "is_manual_edit": false}]}

// ValidationSummaryOut
{"is_valid": true, "failed": 0, "missing": 0, "warning": 0,
 "duplicate_level": "no_duplicate_found",
 "checks": [{"validation_type": "total", "field": "total", "status": "passed",
             "expected": "1130.50", "actual": "1130.50", "message": "Total is internally consistent."}]}
```

Money fields are strings (`"1130.50"`) to avoid float serialization — clients
must parse them as decimals.
