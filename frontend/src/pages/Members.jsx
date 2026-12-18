import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { formatDateTime, humanize, initials } from '../format'
import Icon from '../icons'
import { EmptyState, Spinner, useToast } from '../ui'

const ROLES = [
  ['owner', 'Owner'],
  ['admin', 'Admin'],
  ['finance_manager', 'Finance Manager'],
  ['accountant', 'Accountant'],
  ['reviewer', 'Reviewer'],
  ['viewer', 'Viewer'],
]

export default function Members() {
  const { user, can, refresh } = useAuth()
  const toast = useToast()
  const [members, setMembers] = useState(null)
  const [denied, setDenied] = useState(false)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('accountant')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      setMembers(await api('/organizations/members'))
      setDenied(false)
    } catch (err) {
      setMembers([])
      // 403 = the caller's role lost member:manage (e.g. they demoted
      // themselves). One clear banner beats a repeated generic toast.
      if (err.status === 403) setDenied(true)
      else toast.error('Could not load members', err.message)
    }
  }, [toast])

  useEffect(() => {
    load()
  }, [load])

  const manage = can('member:manage')

  async function addMember(e) {
    e.preventDefault()
    setBusy(true)
    try {
      await api('/organizations/members', {
        method: 'POST',
        body: { email: email.trim(), role },
      })
      toast.success('Member added', `${email} was added to this organization.`)
      setEmail('')
      await load()
    } catch (err) {
      toast.error('Could not add member', err.message)
    } finally {
      setBusy(false)
    }
  }

  async function changeRole(memberId, nextRole) {
    try {
      await api(`/organizations/members/${memberId}`, {
        method: 'PATCH',
        body: { role: nextRole },
      })
      toast.success('Role updated', `Member is now ${humanize(nextRole)}.`)
      if (memberId === user.id) await refresh()
      await load()
    } catch (err) {
      toast.error('Could not update role', err.message)
      await load()
    }
  }

  if (members === null) {
    return (
      <div className="panel panel-pad">
        <Spinner label="Loading members…" />
      </div>
    )
  }

  return (
    <div className="stagger">
      <div className="grid grid-2-1">
        <div className="panel" style={{ overflow: 'hidden' }}>
          <div className="panel-pad" style={{ paddingBottom: 8 }}>
            <div className="panel-title" style={{ marginBottom: 6 }}>
              <Icon name="users" /> Organization members
            </div>
          </div>
          {denied ? (
            <div className="banner banner-warn" style={{ margin: 16 }}>
              <Icon name="shield" />
              <div>
                Your role does not include <b>member:manage</b>, so the member
                list is hidden. An owner can change your role back from their
                account.
              </div>
            </div>
          ) : members.length === 0 ? (
            <EmptyState icon="users" title="No members yet">
              Add an existing user by email to give them access to this workspace.
            </EmptyState>
          ) : (
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>Member</th>
                    <th>Role</th>
                    <th>Added</th>
                  </tr>
                </thead>
                <tbody>
                  {members.map((m) => (
                    <tr key={m.user_id} style={{ cursor: 'default' }}>
                      <td>
                        <div className="row" style={{ gap: 13 }}>
                          <div className="avatar" style={{ width: 36, height: 36 }}>
                            {initials(m.full_name)}
                          </div>
                          <div>
                            <div style={{ fontWeight: 600, fontSize: 14 }}>
                              {m.full_name}
                              {m.user_id === user.id ? (
                                <span className="gold small" style={{ marginLeft: 8 }}>
                                  you
                                </span>
                              ) : null}
                            </div>
                            <div className="muted small">{m.email}</div>
                          </div>
                        </div>
                      </td>
                      <td>
                        {manage ? (
                          <select
                            className="select"
                            style={{ width: 190, padding: '8px 34px 8px 12px' }}
                            value={m.role}
                            onChange={(e) => changeRole(m.user_id, e.target.value)}
                          >
                            {ROLES.map(([v, l]) => (
                              <option key={v} value={v}>
                                {l}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className="badge badge-gold">{humanize(m.role)}</span>
                        )}
                      </td>
                      <td className="muted small">{formatDateTime(m.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="grid" style={{ alignContent: 'start', gap: 20 }}>
          <div className="panel panel-pad">
            <div className="panel-title">
              <Icon name="plus" /> Add member
            </div>
            {!manage ? (
              <div className="banner banner-warn">
                <Icon name="shield" />
                <div>Only owners and admins can manage members.</div>
              </div>
            ) : (
              <form className="auth-form" onSubmit={addMember} style={{ gap: 14 }}>
                <div className="field">
                  <label htmlFor="m-email">Email of an existing user</label>
                  <input
                    id="m-email"
                    className="input"
                    type="email"
                    required
                    placeholder="colleague@company.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="m-role">Role</label>
                  <select
                    id="m-role"
                    className="select"
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                  >
                    {ROLES.map(([v, l]) => (
                      <option key={v} value={v}>
                        {l}
                      </option>
                    ))}
                  </select>
                </div>
                <button className="btn btn-gold" type="submit" disabled={busy}>
                  {busy ? <span className="spinner" /> : <Icon name="plus" />} Add to workspace
                </button>
              </form>
            )}
          </div>

          <div className="panel panel-pad">
            <div className="panel-title">
              <Icon name="shield" /> Role matrix
            </div>
            <div className="muted small" style={{ lineHeight: 1.9 }}>
              <b className="gold">Owner / Admin</b> — everything
              <br />
              <b className="gold">Finance Manager</b> — upload, edit, approve, manage members
              <br />
              <b className="gold">Accountant</b> — upload, edit fields, read audit
              <br />
              <b className="gold">Reviewer</b> — read, edit, decide
              <br />
              <b className="gold">Viewer</b> — read only
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
