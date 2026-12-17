import { useEffect, useState } from 'react'
import { Navigate, NavLink, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import { useAuth } from './auth'
import { initials } from './format'
import Icon from './icons'
import Approvals from './pages/Approvals'
import Dashboard from './pages/Dashboard'
import DocumentDetail from './pages/DocumentDetail'
import Documents from './pages/Documents'
import Login from './pages/Login'
import Members from './pages/Members'
import NotFound from './pages/NotFound'
import Register from './pages/Register'
import { LoadingScreen, useToast } from './ui'

/* ------------------------------------------------------------------ shell */

const TITLES = [
  { match: (p) => p === '/', kicker: 'Overview', title: 'Dashboard' },
  { match: (p) => p.startsWith('/documents'), kicker: 'Intelligence', title: 'Documents' },
  { match: (p) => p.startsWith('/approvals'), kicker: 'Human in the loop', title: 'Approvals' },
  { match: (p) => p.startsWith('/members'), kicker: 'Organization', title: 'Members' },
]

function Sidebar() {
  const { user, logout, can } = useAuth()
  const location = useLocation()
  const [pending, setPending] = useState(0)

  useEffect(() => {
    let cancelled = false
    api('/approvals/pending')
      .then((items) => !cancelled && setPending(items.length))
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [location.pathname])

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">DF</div>
        <div>
          <div className="brand-name">
            Doc<span className="gold-text">Flow</span>
          </div>
          <div className="brand-tag">AI Intelligence</div>
        </div>
      </div>

      <nav className="nav">
        <div className="nav-label">Workspace</div>
        <NavLink to="/" end className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
          <Icon name="dashboard" /> Dashboard
        </NavLink>
        <NavLink
          to="/documents"
          className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
        >
          <Icon name="files" /> Documents
        </NavLink>
        <NavLink
          to="/approvals"
          className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
        >
          <Icon name="checkCircle" /> Approvals
          {pending > 0 ? <span className="nav-count">{pending}</span> : null}
        </NavLink>

        <div className="nav-label">Administration</div>
        <NavLink
          to="/members"
          className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
        >
          <Icon name="users" /> Members
          {!can('member:manage') ? (
            <span className="nav-count" style={{ background: 'transparent', color: 'var(--faint)', border: 'none' }}>
              ro
            </span>
          ) : null}
        </NavLink>
      </nav>

      <div className="side-user">
        <div className="avatar">{initials(user?.full_name)}</div>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div className="side-user-name">{user?.full_name}</div>
          <div className="side-user-role">{user?.role?.replaceAll('_', ' ')}</div>
        </div>
        <button className="btn btn-icon btn-ghost" title="Sign out" onClick={logout}>
          <Icon name="logout" />
        </button>
      </div>
    </aside>
  )
}

function Shell() {
  const location = useLocation()
  const { user, organizations, switchOrg } = useAuth()
  const toast = useToast()
  const entry = TITLES.find((t) => t.match(location.pathname)) || TITLES[0]

  return (
    <div className="shell">
      <Sidebar />
      <div className="main">
        <header className="topbar">
          <div>
            <div className="page-kicker">{entry.kicker}</div>
            <h1 className="page-title">{entry.title}</h1>
          </div>
          <div className="row">
            {organizations.length > 1 ? (
              <select
                className="select"
                style={{ width: 220 }}
                value={user?.organization_id || ''}
                onChange={(e) =>
                  switchOrg(e.target.value).catch((err) => toast.error('Switch failed', err.message))
                }
              >
                {organizations.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
              </select>
            ) : null}
            <NavLink to="/documents?upload=1" className="btn btn-gold">
              <Icon name="upload" /> New upload
            </NavLink>
          </div>
        </header>
        <main className="content page" key={location.pathname}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}

function Protected() {
  const { user, booting } = useAuth()
  if (booting) return <LoadingScreen />
  if (!user) return <Navigate to="/login" replace />
  return <Shell />
}

function PublicOnly({ children }) {
  const { user, booting } = useAuth()
  if (booting) return <LoadingScreen />
  if (user) return <Navigate to="/" replace />
  return children
}

/* ------------------------------------------------------------------- app */

export default function App() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <PublicOnly>
            <Login />
          </PublicOnly>
        }
      />
      <Route
        path="/register"
        element={
          <PublicOnly>
            <Register />
          </PublicOnly>
        }
      />
      <Route element={<Protected />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/documents" element={<Documents />} />
        <Route path="/documents/:id" element={<DocumentDetail />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/members" element={<Members />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
