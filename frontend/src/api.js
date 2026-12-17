// DocFlow AI API client.
//
// - Same-origin in production (FastAPI serves the built frontend), proxied
//   by Vite in development.
// - Access/refresh tokens live in localStorage; a 401 triggers a single
//   single-flight refresh and the original request is retried once.
// - Every request carries the active organization header when one is set.

const BASE = '/api/v1'
const K_ACCESS = 'docflow_access'
const K_REFRESH = 'docflow_refresh'
const K_ORG = 'docflow_org'

export class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

export const tokens = {
  get access() {
    return localStorage.getItem(K_ACCESS)
  },
  get refresh() {
    return localStorage.getItem(K_REFRESH)
  },
  set({ access_token, refresh_token }) {
    if (access_token) localStorage.setItem(K_ACCESS, access_token)
    if (refresh_token) localStorage.setItem(K_REFRESH, refresh_token)
  },
  clear() {
    localStorage.removeItem(K_ACCESS)
    localStorage.removeItem(K_REFRESH)
    localStorage.removeItem(K_ORG)
  },
}

export const org = {
  get id() {
    return localStorage.getItem(K_ORG)
  },
  set(id) {
    if (id) localStorage.setItem(K_ORG, id)
    else localStorage.removeItem(K_ORG)
  },
}

async function toApiError(res) {
  let code = 'unknown_error'
  let message = `Request failed (${res.status}).`
  let details
  try {
    const body = await res.json()
    if (body?.error) {
      code = body.error.code || code
      message = body.error.message || message
      details = body.error.details
    }
  } catch {
    /* non-JSON body: keep the generic message */
  }
  return new ApiError(res.status, code, message, details)
}

let refreshing = null

async function refreshTokens() {
  const refresh_token = tokens.refresh
  if (!refresh_token) return false
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const res = await fetch(`${BASE}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh_token }),
        })
        if (!res.ok) return false
        tokens.set(await res.json())
        return true
      } catch {
        return false
      } finally {
        refreshing = null
      }
    })()
  }
  return refreshing
}

async function request(path, opts) {
  const headers = { ...(opts.headers || {}) }
  if (tokens.access) headers.Authorization = `Bearer ${tokens.access}`
  if (org.id) headers['X-Organization-Id'] = org.id

  let body
  if (opts.formData) {
    body = opts.formData // browser sets the multipart boundary
  } else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.body)
  }

  return fetch(BASE + path, { method: opts.method || 'GET', headers, body })
}

/**
 * Perform an API call.
 * opts: { method, body, formData, headers, raw, signal, _retried }
 * raw=true returns the Response (for downloads); otherwise parses JSON.
 */
export async function api(path, opts = {}) {
  let res = await request(path, opts)

  if (res.status === 401 && !opts._retried && tokens.refresh) {
    const ok = await refreshTokens()
    if (ok) {
      res = await request(path, { ...opts, _retried: true })
    } else {
      tokens.clear()
    }
  }

  if (opts.raw) {
    if (!res.ok) throw await toApiError(res)
    return res
  }

  if (!res.ok) throw await toApiError(res)
  if (res.status === 204) return null
  return res.json()
}

/** Trigger a browser download of an authenticated file endpoint. */
export async function downloadFile(path, filename) {
  const res = await api(path, { raw: true })
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename || 'download'
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
