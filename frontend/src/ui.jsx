import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import Icon from './icons'
import { humanize } from './format'

/* ------------------------------------------------------------------ badges */

const STATUS_STYLE = {
  uploaded: ['badge-muted', false],
  queued: ['badge-blue', true],
  processing: ['badge-violet', true],
  validating: ['badge-violet', true],
  extracted: ['badge-gold', false],
  needs_review: ['badge-amber', false],
  approved: ['badge-green', false],
  rejected: ['badge-red', false],
  failed: ['badge-red', false],
  archived: ['badge-muted', false],
}

const TYPE_STYLE = {
  purchase_invoice: 'badge-gold',
  sales_invoice: 'badge-blue',
  purchase_order: 'badge-violet',
  receipt: 'badge-green',
  credit_note: 'badge-amber',
  delivery_note: 'badge-blue',
  unknown: 'badge-muted',
}

export function StatusBadge({ status }) {
  const [cls, live] = STATUS_STYLE[status] || ['badge-muted', false]
  return (
    <span className={`badge ${cls} ${live ? 'badge-live' : ''}`}>
      <span className="dot" />
      {humanize(status)}
    </span>
  )
}

export function TypeBadge({ type }) {
  const cls = TYPE_STYLE[type] || 'badge-muted'
  return <span className={`badge ${cls}`}>{humanize(type)}</span>
}

/* ------------------------------------------------------------------ toasts */

const ToastContext = createContext(null)

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([])
  const idRef = useRef(0)

  const push = useCallback((type, title, message) => {
    const id = ++idRef.current
    setToasts((prev) => [...prev, { id, type, title, message }])
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 5200)
  }, [])

  // The context value must keep a stable identity: consumers memoize
  // callbacks on it, and a fresh object per render made error paths re-run
  // their effects forever (request + toast spam).
  const toast = useMemo(
    () => ({
      success: (title, message) => push('success', title, message),
      error: (title, message) => push('error', title, message),
      info: (title, message) => push('info', title, message),
    }),
    [push],
  )

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toasts">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.type}`}>
            <Icon name={t.type === 'success' ? 'checkCircle' : t.type === 'error' ? 'xCircle' : 'sparkles'} />
            <div>
              <div className="toast-title">{t.title}</div>
              {t.message ? <div className="toast-msg">{t.message}</div> : null}
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast must be used inside ToastProvider')
  return ctx
}

/* ------------------------------------------------------------------- modal */

export function Modal({ open, onClose, title, subtitle, children, actions }) {
  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => e.key === 'Escape' && onClose?.()
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null
  return (
    <div className="modal-backdrop" onClick={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className="modal panel" role="dialog" aria-modal="true">
        {title ? (
          <>
            <h2>{title}</h2>
            {subtitle ? <div className="sub">{subtitle}</div> : null}
          </>
        ) : null}
        {children}
        {actions ? <div className="modal-actions">{actions}</div> : null}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------ misc pieces */

export function Spinner({ label }) {
  return (
    <div className="row" style={{ gap: 12, color: 'var(--muted)', fontSize: 13.5 }}>
      <span className="spinner" />
      {label ? <span>{label}</span> : null}
    </div>
  )
}

export function LoadingScreen() {
  return (
    <div className="loading-screen">
      <div className="brand-mark gold-text">DF</div>
      <div className="muted small" style={{ letterSpacing: '0.2em', textTransform: 'uppercase' }}>
        DocFlow AI
      </div>
    </div>
  )
}

export function EmptyState({ icon = 'inbox', title, children, action }) {
  return (
    <div className="empty">
      <Icon name={icon} />
      <h3>{title}</h3>
      {children ? <p>{children}</p> : null}
      {action}
    </div>
  )
}

/** Horizontal confidence bar with a colour that reflects the score. */
export function ConfidenceBar({ value }) {
  const pct = Math.round((value ?? 0) * 100)
  const color = value >= 0.85 ? 'var(--green)' : value >= 0.65 ? 'var(--amber)' : 'var(--red)'
  return (
    <div className="conf">
      <div className="conf-top">
        <span>confidence</span>
        <span style={{ color }}>{pct}%</span>
      </div>
      <div className="conf-track">
        <div className="conf-fill" style={{ width: `${pct}%`, background: color }} />
      </div>
    </div>
  )
}

/** Animated SVG ring for a single score (e.g. extraction confidence). */
export function ScoreRing({ value, size = 108, label = 'confidence' }) {
  const pct = Math.max(0, Math.min(1, value ?? 0))
  const r = size / 2 - 9
  const c = 2 * Math.PI * r
  const color = pct >= 0.85 ? '#4fd1a5' : pct >= 0.65 ? '#d8b45f' : '#f27a7a'
  const [offset, setOffset] = useState(c)
  useEffect(() => {
    const t = requestAnimationFrame(() => setOffset(c * (1 - pct)))
    return () => cancelAnimationFrame(t)
  }, [c, pct])
  return (
    <div className="ring-wrap">
      <svg className="ring" width={size} height={size}>
        <circle className="ring-track" cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth="9" />
        <circle
          className="ring-value"
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={color}
          strokeWidth="9"
          strokeDasharray={c}
          strokeDashoffset={offset}
        />
        <text
          x="50%"
          y="50%"
          textAnchor="middle"
          dy="0.36em"
          fill="#ece9e2"
          fontSize="21"
          fontFamily="JetBrains Mono, monospace"
          fontWeight="600"
          transform={`rotate(90 ${size / 2} ${size / 2})`}
        >
          {Math.round(pct * 100)}
        </text>
      </svg>
      <div>
        <div style={{ fontWeight: 600, fontSize: 15 }}>Extraction quality</div>
        <div className="muted small" style={{ marginTop: 4 }}>
          {label} across {Math.round(pct * 100)}% of extracted values
        </div>
      </div>
    </div>
  )
}
