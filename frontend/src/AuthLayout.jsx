import { NavLink } from 'react-router-dom'
import Icon from './icons'

const FEATURES = [
  {
    icon: 'sparkles',
    title: 'AI extraction with evidence',
    body: 'Every field arrives with a confidence score and the exact snippet it was read from.',
  },
  {
    icon: 'shield',
    title: 'Rules, not guesses',
    body: 'A deterministic validation engine checks arithmetic, dates and totals — never the LLM.',
  },
  {
    icon: 'scale',
    title: 'Duplicate protection',
    body: 'Byte-level and semantic checks stop the same invoice from being paid twice.',
  },
  {
    icon: 'checkCircle',
    title: 'Human approval trail',
    body: 'Every decision is recorded in an append-only audit log, per tenant and per role.',
  },
]

/** Shared split-screen shell for the login and registration screens. */
export default function AuthLayout({ title, subtitle, children, footer }) {
  return (
    <div className="auth">
      <section className="auth-brand">
        <div className="brand" style={{ padding: 0 }}>
          <div className="brand-mark">DF</div>
          <div>
            <div className="brand-name">
              Doc<span className="gold-text">Flow</span>
            </div>
            <div className="brand-tag">AI Intelligence</div>
          </div>
        </div>

        <div>
          <h1 className="auth-headline">
            Documents,
            <br />
            <em>decoded.</em>
          </h1>
          <p className="auth-sub">
            Upload a financial document and watch it become validated, evidence-backed,
            approval-ready data — with a human accountable for every decision.
          </p>

          <div className="auth-features">
            {FEATURES.map((f) => (
              <div className="auth-feature" key={f.title}>
                <div className="auth-feature-icon">
                  <Icon name={f.icon} />
                </div>
                <div>
                  <b>{f.title}</b>
                  {f.body}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="auth-foot">
          Multi-tenant · RBAC · Encrypted tokens · Append-only audit &nbsp;—&nbsp; DocFlow AI MVP
        </div>
      </section>

      <section className="auth-form-side">
        <div className="auth-card panel page">
          <h1>{title}</h1>
          <div className="sub">{subtitle}</div>
          {children}
          <div className="auth-switch">{footer}</div>
        </div>
      </section>
    </div>
  )
}

export function AuthSwitch({ to, text, linkText }) {
  return (
    <>
      {text} <NavLink to={to}>{linkText}</NavLink>
    </>
  )
}
