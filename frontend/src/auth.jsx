import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, org, tokens } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [organizations, setOrganizations] = useState([])
  const [booting, setBooting] = useState(true)

  const loadMe = useCallback(async () => {
    const me = await api('/auth/me')
    setUser(me)
    if (!org.id) org.set(me.organization_id)
    return me
  }, [])

  // Boot: if we hold a token, resolve the current user before rendering the app.
  useEffect(() => {
    let cancelled = false
    ;(async () => {
      if (tokens.access) {
        try {
          const me = await loadMe()
          if (!cancelled && me) {
            const orgs = await api('/organizations').catch(() => [])
            if (!cancelled) setOrganizations(orgs)
          }
        } catch {
          if (!cancelled) tokens.clear()
        }
      }
      if (!cancelled) setBooting(false)
    })()
    return () => {
      cancelled = true
    }
  }, [loadMe])

  const login = useCallback(
    async (email, password) => {
      tokens.set(await api('/auth/login', { method: 'POST', body: { email, password } }))
      org.set(null)
      const me = await loadMe()
      setOrganizations(await api('/organizations').catch(() => []))
      return me
    },
    [loadMe],
  )

  const register = useCallback(
    async ({ email, password, full_name, organization_name }) => {
      tokens.set(
        await api('/auth/register', {
          method: 'POST',
          body: { email, password, full_name, organization_name },
        }),
      )
      org.set(null)
      const me = await loadMe()
      setOrganizations(await api('/organizations').catch(() => []))
      return me
    },
    [loadMe],
  )

  const logout = useCallback(() => {
    tokens.clear()
    setUser(null)
    setOrganizations([])
  }, [])

  const switchOrg = useCallback(
    async (organizationId) => {
      org.set(organizationId)
      setUser(await loadMe())
    },
    [loadMe],
  )

  const can = useCallback(
    (permission) => Boolean(user?.permissions?.includes(permission)),
    [user],
  )

  const value = {
    user,
    organizations,
    booting,
    login,
    register,
    logout,
    switchOrg,
    can,
    refresh: loadMe,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
