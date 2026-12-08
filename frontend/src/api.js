// FastAPI istemcisi. Belirteç localStorage'da tutulur.
const TOKEN_KEY = 'sa_token'

export const auth = {
  get token() { return localStorage.getItem(TOKEN_KEY) },
  set(token) { localStorage.setItem(TOKEN_KEY, token) },
  clear() { localStorage.removeItem(TOKEN_KEY) },
}

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status }
}

async function request(path, { method = 'GET', json, form, body } = {}) {
  const headers = {}
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`
  if (json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(json) }
  if (form) { headers['Content-Type'] = 'application/x-www-form-urlencoded'; body = new URLSearchParams(form) }
  const res = await fetch(`/api${path}`, { method, headers, body })
  if (res.status === 401 && path !== '/auth/login') { auth.clear(); window.dispatchEvent(new Event('sa-logout')) }
  if (res.status === 204) return null
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = data.detail
    const msg = typeof d === 'string' ? d : Array.isArray(d) ? d.map(e => e.msg).join(', ') : 'Beklenmeyen bir hata oluştu.'
    throw new ApiError(res.status, msg)
  }
  return data
}

export const api = {
  health: () => request('/health'),
  register: (data) => request('/auth/register', { method: 'POST', json: data }),
  login: (email, password) => request('/auth/login', { method: 'POST', form: { username: email, password } }),
  me: () => request('/auth/me'),

  courses: () => request('/courses'),
  createCourse: (data) => request('/courses', { method: 'POST', json: data }),
  joinCourse: (code) => request('/courses/join', { method: 'POST', json: { join_code: code } }),
  updatePolicy: (id, policy) => request(`/courses/${id}/policy`, { method: 'PUT', json: policy }),

  documents: (cid) => request(`/courses/${cid}/documents`),
  uploadDocument: (cid, file, visibility) => {
    const fd = new FormData(); fd.append('file', file); fd.append('visibility', visibility)
    return request(`/courses/${cid}/documents`, { method: 'POST', body: fd })
  },
  deleteDocument: (id) => request(`/documents/${id}`, { method: 'DELETE' }),

  protectedProblems: (cid) => request(`/courses/${cid}/protected-problems`),
  addProtected: (cid, data) => request(`/courses/${cid}/protected-problems`, { method: 'POST', json: data }),
  deleteProtected: (id) => request(`/protected-problems/${id}`, { method: 'DELETE' }),

  sessions: (cid) => request(`/courses/${cid}/sessions`),
  createSession: (cid) => request(`/courses/${cid}/sessions`, { method: 'POST', json: {} }),
  deleteSession: (id) => request(`/sessions/${id}`, { method: 'DELETE' }),
  messages: (sid) => request(`/sessions/${sid}/messages`),
  send: (sid, content, hint = false) => request(`/sessions/${sid}/messages`, { method: 'POST', json: { content, hint } }),
}
