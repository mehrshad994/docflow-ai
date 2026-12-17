import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { formatMoney, formatRelative, humanize } from '../format'
import Icon from '../icons'
import { StatusBadge, TypeBadge, useToast } from '../ui'

const STAT_CARDS = [
  { key: 'total_documents', label: 'Total documents', icon: 'files', sub: 'ingested in this workspace' },
  { key: 'approved_documents', label: 'Approved', icon: 'checkCircle', tone: 'green', sub: 'cleared by rules & humans' },
  { key: 'pending_reviews', label: 'Needs review', icon: 'alert', tone: 'amber', sub: 'waiting for a decision' },
  { key: 'failed_documents', label: 'Failed', icon: 'xCircle', tone: 'red', sub: 'could not be processed' },
  { key: 'duplicate_warnings', label: 'Duplicate flags', icon: 'copy', tone: 'violet', sub: 'possible re-uploads' },
  { key: 'validation_errors', label: 'Validation errors', icon: 'scale', tone: 'red', sub: 'rule violations found' },
]

// 'copy' is not in the icon set; fall back to a close sibling.
const ICON_ALIAS = { copy: 'link' }

export default function Dashboard() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const toast = useToast()
  const [stats, setStats] = useState(null)
  const [recent, setRecent] = useState([])
  const [failedToLoad, setFailedToLoad] = useState(false)

  const load = useCallback(async () => {
    try {
      const [dash, docs] = await Promise.all([
        api('/dashboard'),
        api('/documents?limit=6&offset=0'),
      ])
      setStats(dash)
      setRecent(docs.items)
      setFailedToLoad(false)
    } catch (err) {
      setFailedToLoad(true)
      toast.error('Could not load dashboard', err.message)
    }
  }, [toast])

  useEffect(() => {
    load()
  }, [load])

  // Light polling while the queue is active so the dashboard feels alive.
  useEffect(() => {
    const active = recent.some((d) => ['queued', 'processing', 'uploaded'].includes(d.processing_status))
    if (!active) return undefined
    const t = setInterval(load, 3500)
    return () => clearInterval(t)
  }, [recent, load])

  const firstName = user?.full_name?.split(' ')[0] || 'there'
  const today = new Date().toLocaleDateString(undefined, {
    weekday: 'long',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })

  const bars = stats
    ? [
        { label: 'Approved', value: stats.approved_documents, tone: 'green' },
        { label: 'Needs review', value: stats.pending_reviews, tone: 'amber' },
        { label: 'Failed', value: stats.failed_documents, tone: 'red' },
        { label: 'Duplicate flags', value: stats.duplicate_warnings, tone: 'blue' },
        { label: 'Validation errors', value: stats.validation_errors, tone: 'red' },
        { label: 'Total ingested', value: stats.total_documents, tone: 'gold' },
      ]
    : []
  const barMax = Math.max(1, ...bars.map((b) => b.value))

  if (failedToLoad) {
    return (
      <div className="banner banner-danger">
        <Icon name="alert" />
        <div>
          <b>Dashboard unavailable.</b> The API did not respond — check that the backend is
          running on port 8000.
        </div>
      </div>
    )
  }

  return (
    <div className="stagger">
      <div className="hero">
        <div>
          <h1>
            Good {new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 18 ? 'afternoon' : 'evening'},{' '}
            <span className="gold-text">{firstName}</span>
          </h1>
          <div className="date">{today}</div>
        </div>
        <div className="row">
          <Link to="/approvals" className="btn">
            <Icon name="checkCircle" /> Review queue
          </Link>
          <Link to="/documents?upload=1" className="btn btn-gold">
            <Icon name="upload" /> Upload document
          </Link>
        </div>
      </div>

      {!stats ? (
        <div className="panel panel-pad">
          <div className="row">
            <span className="spinner" />
            <span className="muted">Loading workspace statistics…</span>
          </div>
        </div>
      ) : (
        <>
          <div className="grid grid-3">
            {STAT_CARDS.map((card) => (
              <div className="panel stat" key={card.key}>
                <div className="stat-label">
                  {card.label}
                  <Icon name={ICON_ALIAS[card.icon] || card.icon} />
                </div>
                <div
                  className="stat-value"
                  style={
                    card.tone === 'green'
                      ? { color: 'var(--green)' }
                      : card.tone === 'amber'
                        ? { color: 'var(--amber)' }
                        : card.tone === 'red'
                          ? { color: 'var(--red)' }
                          : card.tone === 'violet'
                            ? { color: 'var(--violet)' }
                            : undefined
                  }
                >
                  {stats[card.key]}
                </div>
                <div className="stat-sub">{card.sub || humanize(card.key.replace('_documents', ''))}</div>
              </div>
            ))}
          </div>

          <div className="grid grid-2-1">
            <div className="panel panel-pad">
              <div className="panel-title">
                <Icon name="trend" /> Pipeline at a glance
              </div>
              <div className="bars">
                {bars.map((b) => (
                  <div className="bar-row" key={b.label}>
                    <span className="bar-label">{b.label}</span>
                    <div className="bar-track">
                      <div
                        className={`bar-fill ${b.tone === 'gold' ? '' : b.tone}`}
                        style={{ width: `${Math.max((b.value / barMax) * 100, b.value > 0 ? 6 : 0)}%` }}
                      />
                    </div>
                    <span className="bar-value">{b.value}</span>
                  </div>
                ))}
              </div>

              <div className="row-between" style={{ marginTop: 26, paddingTop: 20, borderTop: '1px solid var(--border)' }}>
                <div>
                  <div className="tile-label">Extracted invoice volume</div>
                  <div className="tile-value big" style={{ marginTop: 6 }}>
                    {formatMoney(stats.total_invoice_amount, stats.currency)}
                  </div>
                </div>
                <div className="right">
                  <div className="tile-label">Processed</div>
                  <div className="tile-value" style={{ marginTop: 6 }}>
                    {stats.processed_documents}
                    <span className="muted" style={{ fontSize: 14 }}>
                      {' '}
                      / {stats.total_documents}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="panel panel-pad">
              <div className="panel-title">
                <Icon name="history" /> Recent documents
              </div>
              {recent.length === 0 ? (
                <div className="muted small" style={{ padding: '18px 0' }}>
                  Nothing yet — upload your first document to see it here.
                </div>
              ) : (
                <div className="recent">
                  {recent.map((doc) => (
                    <div
                      className="recent-item"
                      key={doc.id}
                      onClick={() => navigate(`/documents/${doc.id}`)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => e.key === 'Enter' && navigate(`/documents/${doc.id}`)}
                    >
                      <div className="file-icon" style={{ width: 32, height: 38 }}>
                        <Icon name="file" />
                      </div>
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <div className="recent-name">{doc.original_filename}</div>
                        <div className="recent-time">{formatRelative(doc.created_at)}</div>
                      </div>
                      <StatusBadge status={doc.processing_status} />
                    </div>
                  ))}
                </div>
              )}
              <Link to="/documents" className="btn btn-ghost w-full" style={{ marginTop: 16 }}>
                View all documents <Icon name="chevronRight" />
              </Link>
            </div>
          </div>

          <div className="panel panel-pad row-between">
            <div className="row" style={{ gap: 14 }}>
              <div className="auth-feature-icon">
                <Icon name="shield" />
              </div>
              <div>
                <div style={{ fontWeight: 600 }}>Evidence-backed extraction</div>
                <div className="muted small">
                  Every value shown in this workspace carries a confidence score and the source
                  snippet it was read from.
                </div>
              </div>
            </div>
            <TypeBadge type="purchase_invoice" />
          </div>
        </>
      )}
    </div>
  )
}
