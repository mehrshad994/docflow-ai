import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { formatBytes, formatRelative } from '../format'
import Icon from '../icons'
import { EmptyState, Modal, Spinner, StatusBadge, TypeBadge, useToast } from '../ui'

const STATUSES = [
  ['all', 'All'],
  ['needs_review', 'Needs review'],
  ['extracted', 'Extracted'],
  ['approved', 'Approved'],
  ['rejected', 'Rejected'],
  ['failed', 'Failed'],
  ['queued', 'In queue'],
]

const TYPES = [
  ['all', 'All types'],
  ['purchase_invoice', 'Purchase invoice'],
  ['sales_invoice', 'Sales invoice'],
  ['purchase_order', 'Purchase order'],
  ['receipt', 'Receipt'],
  ['credit_note', 'Credit note'],
  ['unknown', 'Unknown'],
]

const ACTIVE = new Set(['uploaded', 'queued', 'processing', 'validating'])

export default function Documents() {
  const navigate = useNavigate()
  const toast = useToast()
  const [params, setParams] = useSearchParams()

  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [status, setStatus] = useState('all')
  const [type, setType] = useState('all')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const limit = 25

  const [uploadOpen, setUploadOpen] = useState(params.get('upload') === '1')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) })
      if (status !== 'all') qs.set('status', status)
      if (type !== 'all') qs.set('document_type', type)
      if (search.trim()) qs.set('search', search.trim())
      const page = await api(`/documents?${qs}`)
      setItems(page.items)
      setTotal(page.total)
    } catch (err) {
      toast.error('Could not load documents', err.message)
    } finally {
      setLoading(false)
    }
  }, [status, type, search, offset, toast])

  useEffect(() => {
    load()
  }, [load])

  // Debounce typing so we do not query on every keystroke.
  const [searchInput, setSearchInput] = useState('')
  useEffect(() => {
    const t = setTimeout(() => {
      setSearch(searchInput)
      setOffset(0)
    }, 350)
    return () => clearTimeout(t)
  }, [searchInput])

  // Poll while anything is still moving through the pipeline.
  const busy = items.some((d) => ACTIVE.has(d.processing_status))
  useEffect(() => {
    if (!busy) return undefined
    const t = setInterval(() => {
      const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) })
      if (status !== 'all') qs.set('status', status)
      if (type !== 'all') qs.set('document_type', type)
      if (search.trim()) qs.set('search', search.trim())
      api(`/documents?${qs}`)
        .then((page) => {
          setItems(page.items)
          setTotal(page.total)
        })
        .catch(() => {})
    }, 3000)
    return () => clearInterval(t)
  }, [busy, status, type, search, offset])

  function closeUpload() {
    setUploadOpen(false)
    if (params.get('upload')) {
      params.delete('upload')
      setParams(params, { replace: true })
    }
  }

  const pages = Math.max(1, Math.ceil(total / limit))
  const page = Math.floor(offset / limit) + 1

  return (
    <div className="stagger">
      <div className="row-between">
        <div className="row" style={{ flex: '1 1 320px', maxWidth: 420 }}>
          <div className="rel w-full">
            <Icon
              name="search"
              style={{
                position: 'absolute',
                left: 14,
                top: '50%',
                transform: 'translateY(-50%)',
                width: 16,
                height: 16,
                color: 'var(--muted)',
              }}
            />
            <input
              className="input"
              style={{ paddingLeft: 42 }}
              placeholder="Search filename or invoice number…"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>
        </div>
        <div className="row" style={{ flexWrap: 'wrap' }}>
          <select
            className="select"
            style={{ width: 170 }}
            value={type}
            onChange={(e) => {
              setType(e.target.value)
              setOffset(0)
            }}
          >
            {TYPES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
          <button className="btn btn-gold" onClick={() => setUploadOpen(true)}>
            <Icon name="upload" /> Upload
          </button>
        </div>
      </div>

      <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
        {STATUSES.map(([v, l]) => (
          <button
            key={v}
            className={`chip ${status === v ? 'active' : ''}`}
            onClick={() => {
              setStatus(v)
              setOffset(0)
            }}
          >
            {l}
          </button>
        ))}
      </div>

      <div className="panel" style={{ overflow: 'hidden' }}>
        {loading && items.length === 0 ? (
          <div className="panel-pad">
            <Spinner label="Loading documents…" />
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon="files"
            title="No documents found"
            action={
              <button className="btn btn-gold" onClick={() => setUploadOpen(true)}>
                <Icon name="upload" /> Upload your first document
              </button>
            }
          >
            {search || status !== 'all' || type !== 'all'
              ? 'Nothing matches the current filters — try clearing them.'
              : 'PDF invoices, receipts and orders land here, get validated and become approval-ready.'}
          </EmptyState>
        ) : (
          <>
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>Document</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Size</th>
                    <th>Uploaded</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {items.map((doc) => (
                    <tr key={doc.id} onClick={() => navigate(`/documents/${doc.id}`)}>
                      <td>
                        <div className="file-cell">
                          <div className="file-icon">
                            <Icon name="file" />
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div className="file-name">{doc.original_filename}</div>
                            <div className="file-meta">{doc.page_count} page(s)</div>
                          </div>
                        </div>
                      </td>
                      <td>
                        <TypeBadge type={doc.document_type} />
                      </td>
                      <td>
                        <StatusBadge status={doc.processing_status} />
                        {doc.processing_error ? (
                          <div className="small red" style={{ marginTop: 5, maxWidth: 260 }}>
                            {doc.processing_error}
                          </div>
                        ) : null}
                      </td>
                      <td className="mono muted">{formatBytes(doc.file_size)}</td>
                      <td className="muted small">{formatRelative(doc.created_at)}</td>
                      <td className="right">
                        <Icon name="chevronRight" style={{ color: 'var(--faint)', width: 16 }} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <span>
                {total} document{total === 1 ? '' : 's'} · page {page} of {pages}
              </span>
              <div className="row">
                <button
                  className="btn btn-sm"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - limit))}
                >
                  <Icon name="chevronLeft" /> Prev
                </button>
                <button
                  className="btn btn-sm"
                  disabled={offset + limit >= total}
                  onClick={() => setOffset(offset + limit)}
                >
                  Next <Icon name="chevronRight" />
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      <UploadModal open={uploadOpen} onClose={closeUpload} onUploaded={load} />
    </div>
  )
}

/* --------------------------------------------------------------- upload */

function UploadModal({ open, onClose, onUploaded }) {
  const toast = useToast()
  const navigate = useNavigate()
  const inputRef = useRef(null)
  const [file, setFile] = useState(null)
  const [drag, setDrag] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (open) {
      setFile(null)
      setError(null)
      setBusy(false)
    }
  }, [open])

  function pick(files) {
    const f = files?.[0]
    if (!f) return
    setError(null)
    setFile(f)
  }

  async function upload() {
    if (!file) return
    setBusy(true)
    setError(null)
    const fd = new FormData()
    fd.append('file', file)
    try {
      const doc = await api('/documents/upload', { method: 'POST', formData: fd })
      toast.success('Upload accepted', `${doc.original_filename} was queued for processing.`)
      onUploaded?.()
      onClose()
      navigate(`/documents/${doc.id}`)
    } catch (err) {
      setError(err.message || 'Upload failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Upload document"
      subtitle="PDF, PNG or JPEG — up to 20 MB. Magic bytes are verified server-side."
      actions={
        <>
          <button className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="btn btn-gold" onClick={upload} disabled={!file || busy}>
            {busy ? <span className="spinner" /> : <Icon name="upload" />}
            {busy ? 'Uploading…' : 'Upload & process'}
          </button>
        </>
      }
    >
      {error ? <div className="form-error" style={{ marginBottom: 16 }}>{error}</div> : null}

      <div
        className={`dropzone ${drag ? 'drag' : ''}`}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          pick(e.dataTransfer.files)
        }}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => e.key === 'Enter' && inputRef.current?.click()}
      >
        <Icon name="upload" />
        <div className="dropzone-title">Drop a document here</div>
        <div className="dropzone-sub">or click to browse your files</div>
        {file ? (
          <div className="dropzone-file">
            {file.name} · {formatBytes(file.size)}
          </div>
        ) : null}
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          hidden
          onChange={(e) => pick(e.target.files)}
        />
      </div>

      <div className="banner banner-info" style={{ marginTop: 18 }}>
        <Icon name="sparkles" />
        <div>
          The pipeline will classify the document, extract fields with evidence, run the
          deterministic validation engine and check for duplicates — then hand it to review.
        </div>
      </div>
    </Modal>
  )
}
