import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import AuthLayout, { AuthSwitch } from '../AuthLayout'
import { useToast } from '../ui'

export default function Register() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const toast = useToast()
  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    organization_name: '',
  })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }))

  async function onSubmit(e) {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      const me = await register({ ...form, email: form.email.trim() })
      toast.success(`Welcome, ${me.full_name.split(' ')[0]}`, 'Your workspace is ready.')
      navigate('/')
    } catch (err) {
      setError(err.message || 'Registration failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout
      title="Create workspace"
      subtitle="Register as the owner of a new organization."
      footer={<AuthSwitch to="/login" text="Already registered?" linkText="Sign in" />}
    >
      <form className="auth-form" onSubmit={onSubmit}>
        {error ? <div className="form-error">{error}</div> : null}

        <div className="field">
          <label htmlFor="full_name">Full name</label>
          <input
            id="full_name"
            className="input"
            required
            minLength={2}
            placeholder="Alex Morgan"
            value={form.full_name}
            onChange={set('full_name')}
          />
        </div>

        <div className="field">
          <label htmlFor="email">Work email</label>
          <input
            id="email"
            className="input"
            type="email"
            autoComplete="email"
            required
            placeholder="you@company.com"
            value={form.email}
            onChange={set('email')}
          />
        </div>

        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            className="input"
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            placeholder="At least 8 characters"
            value={form.password}
            onChange={set('password')}
          />
        </div>

        <div className="field">
          <label htmlFor="org">Organization name</label>
          <input
            id="org"
            className="input"
            required
            minLength={2}
            placeholder="Acme Finance GmbH"
            value={form.organization_name}
            onChange={set('organization_name')}
          />
        </div>

        <button className="btn btn-gold w-full" type="submit" disabled={busy} style={{ marginTop: 6 }}>
          {busy ? <span className="spinner" /> : null}
          {busy ? 'Creating…' : 'Create workspace'}
        </button>
      </form>
    </AuthLayout>
  )
}
