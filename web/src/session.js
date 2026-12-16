import { reactive } from 'vue'
import { api } from './api'

export const session = reactive({ user: null, loaded: false, links: {}, canSignUntil: 0 })
export const notice = reactive({ show: false, text: '', color: 'success' })

export function say(text, color = 'success') {
  Object.assign(notice, { show: true, text, color })
}

export function fail(error) {
  say(error.detail ? `${error.message} (${error.detail})` : error.message, 'error')
}

export async function load() {
  const data = await api.get('/api/session')
  session.user = data.user
  session.links = data.links || {}
  session.canSignUntil = data.can_sign_until || 0
  session.loaded = true
  return session.user
}

// Leaving always works on the screen, whatever the server answers: when the
// session has already ended there (it lasts eight hours), there is nothing
// left to close.
export async function logout() {
  try { await api.post('/api/logout') } catch (error) { /* already out */ }
  session.user = null
}

// The server no longer knows this person: the screens must not keep showing them as signed in.
export function expired() {
  if (!session.user) return false
  session.user = null
  return true
}
