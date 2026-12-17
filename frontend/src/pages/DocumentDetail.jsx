import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, downloadFile } from '../api'
import { useAuth } from '../auth'
import {
  formatBytes,
  formatDateTime,
  formatMoney,
  formatRelative,
  humanize,
  truncateHash,
} from '../format'
import Icon from '../icons'
import {
  ConfidenceBar,
  EmptyState,
  Modal,
  ScoreRing,
  Spinner,
  StatusBadge,
  TypeBadge,
  useToast,
} from '../ui'

const TABS = [
  ['overview', 'Overview'],
  ['extraction', 'Extraction'],
  ['validation', 'Validation'],
  ['approvals', 'Approvals'],
  ['audit', 'Audit'],
]

const ACTIVE = new Set(['uploaded', 'queued', 'processing', 'validating'])

export default function DocumentDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const toast = useToast()
  const { can } = useAuth()

  const [doc, setDoc] = useState(null)
  const [extraction, setExtraction] = useState(null)
  const [validation, setValidation] = useState(null)
  const [approvals, setApprovals] = useState(null)
  const [audit, setAudit] = useState(null)
  const [duplicates, setDuplicates] = useState(null)
  const [notFound, setNotFound] = useState(false)
  const [tab, setTab] = useState('overview')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const d = await api(`/documents/${id}`)
      setDoc(d)
      const [ex, val, appr] = await Promise.all([
        api(`/documents/${id}/extraction`).catch(() => null),
        api(`/documents/${id}/validation`).catch(() => null),
        api(`/documents/${id}/approvals`).catch(() => []),
      ])
      setExtraction(ex)
      setValidation(val)
      setApprovals(appr)
      if (can('audit:read')) {
        setAudit(await api(`/documents/${id}/audit`).catch(() => []))
      }
      api(`/documents/${id}/duplicates`).then(setDuplicates).catch(() => setDuplicates(null))
    } catch (err) {
      if (err.status === 404) setNotFound(true)
      else toast.error('Could not load document', err.message)
    }
  }, [id, can, toast])

  useEffect(() => {
    setDoc(null)
    setTab('overview')
    setNotFound(false)
    load()
  }, [load])

  // Poll while the pipeline is still working on this document.
  useEffect(() => {
    if (!doc || !ACTIVE.has(doc.processing_status)) return undefined
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [doc, load])

  async function retry() {
    setBusy(true)
    try {
      setDoc(await api(`/documents/${id}/retry`, { method: 'POST' }))
      toast.success('Requeued', 'The document will be processed again.')
      load()
    } catch (err) {
      toast.error('Retry failed', err.message)
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    setBusy(true)
    try {
      await api(`/documents/${id}`, { method: 'DELETE' })
      toast.success('Document deleted', 'The file and all derived data were removed.')
      navigate('/documents')
    } catch (err) {
      toast.error('Delete failed', err.message)
      setBusy(false)
    }
  }

  if (notFound) {
    return (
      <EmptyState icon="files" title="Document not found">
        It may have been deleted, or it belongs to another organization.{' '}
        <Link to="/documents" className="gold">
          Back to documents
        </Link>
      </EmptyState>
    )
  }

  if (!doc) {
    return (
      <div className="panel panel-pad">
        <Spinner label="Loading document…" />
      </div>
    )
  }

  const processing = ACTIVE.has(doc.processing_status)

  return (
    <div className="stagger">
      {/* ------------------------------------------------------- header */}
      <div className="detail-head">
        <div className="detail-title">
          <div className="file-icon">
            <Icon name="file" />
          </div>
          <div style={{ minWidth: 0 }}>
            <div className="row" style={{ gap: 12, marginBottom: 6 }}>
              <StatusBadge status={doc.processing_status} />
              <TypeBadge type={doc.document_type} />
            </div>
            <h1 className="detail-name">{doc.original_filename}</h1>
            <div className="detail-meta">
              <span>{formatBytes(doc.file_size)}</span>
              <span>{doc.page_count} page(s)</span>
              <span>{formatRelative(doc.created_at)}</span>
              <span title={doc.sha256_hash}>{truncateHash(doc.sha256_hash)}</span>
            </div>
          </div>
        </div>

        <div className="detail-actions">
          <button
            className="btn"
            onClick={() => downloadFile(`/documents/${id}/file`, doc.original_filename)}
          >
            <Icon name="download" /> Download
          </button>
          {doc.processing_status === 'failed' ? (
            <button className="btn" onClick={retry} disabled={busy}>
              <Icon name="retry" /> Retry
            </button>
          ) : null}
          {can('document:delete') ? (
            <button className="btn btn-danger" onClick={() => setConfirmDelete(true)}>
              <Icon name="trash" /> Delete
            </button>
          ) : null}
        </div>
      </div>

      {doc.processing_error ? (
        <div className="banner banner-danger">
          <Icon name="alert" />
          <div>
            <b>Processing failed.</b> {doc.processing_error}
          </div>
        </div>
      ) : null}

      {processing ? (
        <div className="banner banner-info">
          <span className="spinner" />
          <div>
            The pipeline is working on this document — classification, extraction, validation
            and duplicate checks run automatically. This view refreshes itself.
          </div>
        </div>
      ) : null}

      {duplicates && duplicates.duplicate_level !== 'no_duplicate_found' ? (
        <div className="banner banner-warn">
          <Icon name="link" />
          <div>
            <b>{humanize(duplicates.duplicate_level)}.</b> {duplicates.reason}{' '}
            {duplicates.matched_document_id ? (
              <Link className="gold" to={`/documents/${duplicates.matched_document_id}`}>
                Open matched document →
              </Link>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* --------------------------------------------------------- tabs */}
      <div className="tabs">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            className={`tab ${tab === key ? 'active' : ''}`}
            onClick={() => setTab(key)}
          >
            {label}
            {key === 'approvals' && approvals?.length ? (
              <span className="tab-count">{approvals.length}</span>
            ) : null}
            {key === 'validation' && validation ? (
              <span className="tab-count">
                {validation.failed + validation.missing > 0 ? '!' : '✓'}
              </span>
            ) : null}
          </button>
        ))}
      </div>

      {tab === 'overview' ? <Overview doc={doc} validation={validation} extraction={extraction} /> : null}
      {tab === 'extraction' ? (
        <ExtractionTab
          id={id}
          extraction={extraction}
          canEdit={can('extraction:edit')}
          onSaved={() => {
            load()
          }}
        />
      ) : null}
      {tab === 'validation' ? <ValidationTab validation={validation} /> : null}
      {tab === 'approvals' ? (
        <ApprovalsTab
          id={id}
          doc={doc}
          approvals={approvals}
          canDecide={can('approval:decide')}
          onDecided={load}
        />
      ) : null}
      {tab === 'audit' ? (
        <AuditTab audit={audit} allowed={can('audit:read')} loading={audit === null} />
      ) : null}

      <Modal
        open={confirmDelete}
        onClose={() => setConfirmDelete(false)}
        title="Delete this document?"
        subtitle="The original file, extracted data, validation results and audit references will be removed. This cannot be undone."
        actions={
          <>
            <button className="btn" onClick={() => setConfirmDelete(false)} disabled={busy}>
              Keep it
            </button>
            <button className="btn btn-reject" onClick={remove} disabled={busy}>
              {busy ? <span className="spinner" /> : <Icon name="trash" />} Delete permanently
            </button>
          </>
        }
      />
    </div>
  )
}

/* ------------------------------------------------------------- overview */

function Overview({ doc, validation, extraction }) {
  return (
    <div className="grid grid-2-1 page">
      <div className="panel panel-pad">
        <div className="panel-title">
          <Icon name="file" /> File details
        </div>
        <dl className="kv">
          <dt>Filename</dt>
          <dd>{doc.original_filename}</dd>
          <dt>MIME type</dt>
          <dd>{doc.mime_type}</dd>
          <dt>Size</dt>
          <dd>{formatBytes(doc.file_size)}</dd>
          <dt>SHA-256</dt>
          <dd title={doc.sha256_hash}>{doc.sha256_hash}</dd>
          <dt>Document type</dt>
          <dd>{humanize(doc.document_type)}</dd>
          <dt>Status</dt>
          <dd>
            <StatusBadge status={doc.processing_status} />
          </dd>
          <dt>Uploaded</dt>
          <dd>{formatDateTime(doc.created_at)}</dd>
          <dt>Last update</dt>
          <dd>{formatDateTime(doc.updated_at)}</dd>
        </dl>
      </div>

      <div className="grid" style={{ gap: 20, alignContent: 'start' }}>
        <div className="panel panel-pad">
          <div className="panel-title">
            <Icon name="sparkles" /> Extraction
          </div>
          {extraction && extraction.extraction_confidence != null ? (
            <ScoreRing value={extraction.extraction_confidence} />
          ) : (
            <div className="muted small">No extraction data yet.</div>
          )}
        </div>

        <div className="panel panel-pad">
          <div className="panel-title">
            <Icon name="shield" /> Validation
          </div>
          {!validation ? (
            <div className="muted small">Not run yet.</div>
          ) : (
            <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
              <span className="badge badge-green">
                <span className="dot" /> {validation.passed} passed
              </span>
              <span className="badge badge-red">
                <span className="dot" /> {validation.failed} failed
              </span>
              <span className="badge badge-blue">
                <span className="dot" /> {validation.missing} missing
              </span>
              <span className="badge badge-amber">
                <span className="dot" /> {validation.warnings} warnings
              </span>
            </div>
          )}
        </div>

        <div className="panel panel-pad">
          <div className="panel-title">
            <Icon name="coin" /> Invoice total
          </div>
          {extraction?.invoice?.total != null ? (
            <div className="tile-value big">
              {formatMoney(extraction.invoice.total, extraction.invoice.currency)}
            </div>
          ) : (
            <div className="muted small">No invoice extracted.</div>
          )}
        </div>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------ extraction */

function ExtractionTab({ id, extraction, canEdit, onSaved }) {
  const toast = useToast()
  const [editing, setEditing] = useState(null)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)

  if (!extraction) {
    return (
      <div className="panel panel-pad page">
        <Spinner label="Loading extraction…" />
      </div>
    )
  }

  const { invoice, fields } = extraction

  async function save(fieldName) {
    setSaving(true)
    try {
      await api(`/documents/${id}/extraction/fields/${encodeURIComponent(fieldName)}`, {
        method: 'PATCH',
        body: { field_value: draft },
      })
      toast.success('Field updated', `${humanize(fieldName)} was corrected and re-validated.`)
      setEditing(null)
      onSaved?.()
    } catch (err) {
      toast.error('Update failed', err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="grid page" style={{ gap: 24 }}>
      <div className="grid grid-2-1">
        <div className="panel panel-pad">
          <div className="panel-title">
            <Icon name="coin" /> Extracted invoice
          </div>
          {!invoice || !invoice.id ? (
            <EmptyState icon="file" title="No invoice extracted">
              This document was not classified as an invoice-like document, so no values were
              invented.
            </EmptyState>
          ) : (
            <>
              <div className="grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', gap: 12 }}>
                <div className="tile">
                  <div className="tile-label">Invoice number</div>
                  <div className="tile-value">{invoice.invoice_number || '—'}</div>
                </div>
                <div className="tile">
                  <div className="tile-label">Issue date</div>
                  <div className="tile-value">{invoice.issue_date || '—'}</div>
                </div>
                <div className="tile">
                  <div className="tile-label">Due date</div>
                  <div className="tile-value">{invoice.due_date || '—'}</div>
                </div>
                <div className="tile">
                  <div className="tile-label">Subtotal</div>
                  <div className="tile-value">{formatMoney(invoice.subtotal, invoice.currency)}</div>
                </div>
                <div className="tile">
                  <div className="tile-label">Discount</div>
                  <div className="tile-value">{formatMoney(invoice.discount, invoice.currency)}</div>
                </div>
                <div className="tile">
                  <div className="tile-label">Tax ({invoice.tax_rate ?? '—'}%)</div>
                  <div className="tile-value">
                    {formatMoney(invoice.tax_amount, invoice.currency)}
                  </div>
                </div>
              </div>

              <div
                className="row-between"
                style={{ marginTop: 14, paddingTop: 16, borderTop: '1px solid var(--border)' }}
              >
                <div>
                  <div className="tile-label">Grand total</div>
                  <div className="tile-value big" style={{ marginTop: 4 }}>
                    {formatMoney(invoice.total, invoice.currency)}
                  </div>
                </div>
                {invoice.supplier ? (
                  <div className="right">
                    <div className="tile-label">Supplier</div>
                    <div style={{ fontWeight: 600, marginTop: 5 }}>{invoice.supplier.name}</div>
                    <div className="muted small mono">
                      {invoice.supplier.tax_id || 'no tax id'}
                    </div>
                  </div>
                ) : null}
              </div>

              {invoice.line_items?.length ? (
                <div className="table-wrap" style={{ marginTop: 20 }}>
                  <table className="data">
                    <thead>
                      <tr>
                        <th>#</th>
                        <th>Description</th>
                        <th>Qty</th>
                        <th>Unit price</th>
                        <th>Tax %</th>
                        <th className="right">Line total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {invoice.line_items.map((li) => (
                        <tr key={li.id} style={{ cursor: 'default' }}>
                          <td className="mono muted">{li.position}</td>
                          <td>{li.description || '—'}</td>
                          <td className="mono">{li.quantity ?? '—'}</td>
                          <td className="mono">{li.unit_price ?? '—'}</td>
                          <td className="mono">{li.tax_rate ?? '—'}</td>
                          <td className="mono right gold">{li.line_total ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </>
          )}
        </div>

        <div className="panel panel-pad" style={{ alignContent: 'start' }}>
          <div className="panel-title">
            <Icon name="sparkles" /> Confidence
          </div>
          <ScoreRing value={extraction.extraction_confidence ?? 0} />
          <div className="muted small" style={{ marginTop: 18, lineHeight: 1.7 }}>
            Confidence is stored <b>per field</b> and shown below next to the exact evidence
            snippet each value was read from.
          </div>
        </div>
      </div>

      <div className="panel" style={{ overflow: 'hidden' }}>
        <div className="panel-pad" style={{ paddingBottom: 8 }}>
          <div className="panel-title" style={{ marginBottom: 8 }}>
            <Icon name="edit" /> Extracted fields
            {canEdit ? (
              <span className="muted" style={{ fontWeight: 400, textTransform: 'none', letterSpacing: 0 }}>
                — click the pencil to correct a value; validation re-runs automatically
              </span>
            ) : null}
          </div>
        </div>

        {!fields?.length ? (
          <div className="empty" style={{ padding: '34px 24px' }}>
            <p className="muted">No fields were extracted from this document.</p>
          </div>
        ) : (
          <div>
            {fields.map((f) => (
              <div className="field-row" key={f.field_name}>
                <div className="field-name">
                  {humanize(f.field_name)}
                  {f.is_manual_edit ? <span className="edit-flag">edited</span> : null}
                </div>

                <div>
                  {editing === f.field_name ? (
                    <div className="inline-edit">
                      <input
                        className="input"
                        autoFocus
                        value={draft}
                        onChange={(e) => setDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') save(f.field_name)
                          if (e.key === 'Escape') setEditing(null)
                        }}
                        placeholder="Leave empty to clear"
                      />
                      <button
                        className="btn btn-gold btn-sm"
                        onClick={() => save(f.field_name)}
                        disabled={saving}
                      >
                        {saving ? <span className="spinner" /> : <Icon name="check" />} Save
                      </button>
                      <button className="btn btn-sm" onClick={() => setEditing(null)}>
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <div className={`field-value ${f.field_value == null ? 'null' : ''}`}>
                      {f.field_value == null ? 'not present in document' : f.field_value}
                      {canEdit ? (
                        <button
                          className="btn btn-icon btn-ghost"
                          title="Correct this value"
                          style={{ marginLeft: 10, padding: 4 }}
                          onClick={() => {
                            setEditing(f.field_name)
                            setDraft(f.field_value ?? '')
                          }}
                        >
                          <Icon name="edit" style={{ width: 14, height: 14 }} />
                        </button>
                      ) : null}
                    </div>
                  )}
                </div>

                <ConfidenceBar value={f.confidence} />

                {f.evidence_text ? (
                  <div className="evidence">
                    “{f.evidence_text}”
                    {f.evidence_page ? <span className="muted"> — page {f.evidence_page}</span> : null}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------ validation */

function ValidationTab({ validation }) {
  if (!validation) {
    return (
      <div className="panel panel-pad page">
        <Spinner label="Loading validation…" />
      </div>
    )
  }

  const checks = validation.checks || []
  const ruleChecks = checks.filter((c) => c.validation_type !== 'duplicate')
  const dupCheck = checks.find((c) => c.validation_type === 'duplicate')

  return (
    <div className="grid page" style={{ gap: 24 }}>
      <div className="grid grid-4">
        <div className="panel stat" style={{ padding: '18px 20px' }}>
          <div className="stat-label">Passed</div>
          <div className="stat-value" style={{ color: 'var(--green)', fontSize: 32 }}>
            {validation.passed}
          </div>
        </div>
        <div className="panel stat" style={{ padding: '18px 20px' }}>
          <div className="stat-label">Failed</div>
          <div className="stat-value" style={{ color: 'var(--red)', fontSize: 32 }}>
            {validation.failed}
          </div>
        </div>
        <div className="panel stat" style={{ padding: '18px 20px' }}>
          <div className="stat-label">Missing</div>
          <div className="stat-value" style={{ color: 'var(--blue)', fontSize: 32 }}>
            {validation.missing}
          </div>
        </div>
        <div className="panel stat" style={{ padding: '18px 20px' }}>
          <div className="stat-label">Warnings</div>
          <div className="stat-value" style={{ color: 'var(--amber)', fontSize: 32 }}>
            {validation.warnings}
          </div>
        </div>
      </div>

      <div
        className={`banner ${validation.is_valid ? 'banner-info' : 'banner-danger'}`}
        style={{ alignItems: 'center' }}
      >
        <Icon name={validation.is_valid ? 'checkCircle' : 'alert'} />
        <div style={{ fontSize: 14.5 }}>
          <b>
            {validation.is_valid
              ? 'All deterministic checks passed.'
              : 'This document has blocking validation issues.'}
          </b>{' '}
          {validation.is_valid
            ? 'The arithmetic and format of this invoice are internally consistent.'
            : 'A human should correct the highlighted fields before approval.'}
        </div>
      </div>

      <div className="grid grid-2-1">
        <div className="panel" style={{ overflow: 'hidden' }}>
          <div className="panel-pad" style={{ paddingBottom: 6 }}>
            <div className="panel-title" style={{ marginBottom: 6 }}>
              <Icon name="scale" /> Rule engine results
            </div>
          </div>
          {ruleChecks.length === 0 ? (
            <div className="empty" style={{ padding: '30px 24px' }}>
              <p className="muted">No validation checks have run yet.</p>
            </div>
          ) : (
            ruleChecks.map((c) => (
              <div className="check" key={c.id}>
                <div className={`check-icon ${c.status}`}>
                  <Icon
                    name={
                      c.status === 'passed'
                        ? 'check'
                        : c.status === 'failed'
                          ? 'x'
                          : c.status === 'missing'
                            ? 'search'
                            : 'alert'
                    }
                  />
                </div>
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="check-title">
                    {humanize(c.validation_type)}
                    {c.field ? <span className="muted small mono">field: {c.field}</span> : null}
                    <span className={`badge badge-${c.status === 'passed' ? 'green' : c.status === 'failed' ? 'red' : c.status === 'missing' ? 'blue' : 'amber'}`}>
                      {c.status}
                    </span>
                  </div>
                  {c.message ? <div className="check-msg">{c.message}</div> : null}
                  {c.expected_value || c.actual_value ? (
                    <div className="check-values">
                      {c.expected_value ? (
                        <span>
                          expected <b>{c.expected_value}</b>
                        </span>
                      ) : null}
                      {c.actual_value ? (
                        <span>
                          actual <b>{c.actual_value}</b>
                        </span>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
            ))
          )}
        </div>

        <div className="panel panel-pad" style={{ alignContent: 'start' }}>
          <div className="panel-title">
            <Icon name="link" /> Duplicate detection
          </div>
          {!dupCheck ? (
            <div className="muted small">The duplicate check has not run for this document.</div>
          ) : (
            <>
              <div
                className={`badge ${
                  dupCheck.status === 'passed'
                    ? 'badge-green'
                    : dupCheck.status === 'warning'
                      ? 'badge-amber'
                      : 'badge-red'
                }`}
                style={{ fontSize: 12.5, padding: '7px 14px' }}
              >
                <span className="dot" />
                {humanize(validation.duplicate_level || 'no_duplicate_found')}
              </div>
              <div className="muted small" style={{ marginTop: 14, lineHeight: 1.7 }}>
                {dupCheck.message}
              </div>
              {dupCheck.details?.matched_document_id ? (
                <Link
                  className="btn btn-sm"
                  style={{ marginTop: 16 }}
                  to={`/documents/${dupCheck.details.matched_document_id}`}
                >
                  Open matched document <Icon name="chevronRight" />
                </Link>
              ) : null}
            </>
          )}
        </div>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------- approvals */

function ApprovalsTab({ id, doc, approvals, canDecide, onDecided }) {
  const toast = useToast()
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)

  const reviewable = ['extracted', 'needs_review', 'needs_correction'].includes(
    doc.processing_status,
  )

  async function decide(status) {
    setBusy(true)
    try {
      await api(`/documents/${id}/approval`, {
        method: 'POST',
        body: { status, comment: comment.trim() || null },
      })
      toast.success(
        status === 'approved' ? 'Approved' : status === 'rejected' ? 'Rejected' : 'Sent back',
        'The decision was recorded in the audit trail.',
      )
      setComment('')
      onDecided?.()
    } catch (err) {
      toast.error('Decision failed', err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid grid-2-1 page">
      <div className="panel panel-pad">
        <div className="panel-title">
          <Icon name="history" /> Decision history
        </div>
        {!approvals?.length ? (
          <div className="muted small" style={{ padding: '10px 0' }}>
            No decisions yet — this document is waiting for a reviewer.
          </div>
        ) : (
          <div className="timeline">
            {approvals.map((a) => (
              <div className="tl-item" key={a.id}>
                <div className="tl-time">{formatDateTime(a.created_at)}</div>
                <div className="tl-title row" style={{ gap: 10 }}>
                  <StatusBadge status={a.status === 'needs_correction' ? 'needs_review' : a.status} />
                  <span className="muted small mono">by {truncateHash(a.reviewer_id)}</span>
                </div>
                {a.comment ? <div className="tl-body">“{a.comment}”</div> : null}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel panel-pad" style={{ alignContent: 'start' }}>
        <div className="panel-title">
          <Icon name="checkCircle" /> Your decision
        </div>

        {!canDecide ? (
          <div className="banner banner-warn">
            <Icon name="shield" />
            <div>Your role does not include the approval:decide permission.</div>
          </div>
        ) : !reviewable ? (
          <div className="banner banner-info">
            <Icon name="clock" />
            <div>
              This document must finish processing before it can be decided (current status:{' '}
              {humanize(doc.processing_status)}).
            </div>
          </div>
        ) : null}

        <div className="decide" style={{ marginTop: canDecide && reviewable ? 0 : 16 }}>
          <div className="field">
            <label htmlFor="comment">Comment (optional)</label>
            <textarea
              id="comment"
              className="textarea"
              placeholder="Why are you approving or rejecting this document?"
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              disabled={!canDecide || !reviewable || busy}
            />
          </div>
          <div className="decide-actions">
            <button
              className="btn btn-approve"
              onClick={() => decide('approved')}
              disabled={!canDecide || !reviewable || busy}
            >
              {busy ? <span className="spinner" /> : <Icon name="check" />} Approve
            </button>
            <button
              className="btn"
              onClick={() => decide('needs_correction')}
              disabled={!canDecide || !reviewable || busy}
            >
              <Icon name="edit" /> Request correction
            </button>
            <button
              className="btn btn-reject"
              onClick={() => decide('rejected')}
              disabled={!canDecide || !reviewable || busy}
            >
              <Icon name="xCircle" /> Reject
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

/* ----------------------------------------------------------------- audit */

function AuditTab({ audit, allowed, loading }) {
  if (!allowed) {
    return (
      <div className="banner banner-warn page">
        <Icon name="shield" />
        <div>Your role does not include the audit:read permission.</div>
      </div>
    )
  }
  if (loading) {
    return (
      <div className="panel panel-pad page">
        <Spinner label="Loading audit trail…" />
      </div>
    )
  }
  if (!audit?.length) {
    return (
      <div className="panel panel-pad page">
        <EmptyState icon="history" title="No audit entries">
          Every upload, edit, approval and deletion is recorded here automatically.
        </EmptyState>
      </div>
    )
  }
  return (
    <div className="panel panel-pad page">
      <div className="panel-title">
        <Icon name="history" /> Audit trail (append-only)
      </div>
      <div className="timeline">
        {audit.map((entry) => (
          <div className="tl-item" key={entry.id}>
            <div className="tl-time">{formatDateTime(entry.created_at)}</div>
            <div className="tl-title">{humanize(entry.action)}</div>
            <div className="tl-body mono" style={{ fontSize: 12.5 }}>
              user {truncateHash(entry.user_id)}
              {entry.metadata && Object.keys(entry.metadata).length ? (
                <> · {JSON.stringify(entry.metadata)}</>
              ) : null}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
