// The screens use the manager's interface and nothing else.
import { t } from './i18n'

export class ApiError extends Error {
  constructor(status, body) {
    super((body && body.message) || t('error.generic'))
    this.status = status
    this.code = body && body.error
    this.detail = body && body.detail
    this.problems = (body && body.problemas) || []
  }
}

async function call(method, path, { json, form, raw } = {}) {
  const options = { method, headers: { 'X-Requested-With': 'casefile' }, credentials: 'same-origin' }
  if (json !== undefined) {
    options.headers['Content-Type'] = 'application/json'
    options.body = JSON.stringify(json)
  } else if (form) {
    options.body = form
  }
  let answer
  try {
    answer = await fetch(path, options)
  } catch (failure) {
    throw new ApiError(0, { message: t('error.network') })
  }
  if (!answer.ok) {
    // signed in on the screen, not on the server: the session ended
    if (answer.status === 401 && !path.startsWith('/api/login') && !path.startsWith('/api/confirm-password')) window.dispatchEvent(new Event('session-ended'))
    let body = null
    try { body = await answer.json() } catch (failure) { /* not JSON */ }
    throw new ApiError(answer.status, body)
  }
  return raw ? answer : answer.json()
}

export const api = {
  get: (path) => call('GET', path),
  post: (path, json = {}) => call('POST', path, { json }),
  upload: (path, form) => call('POST', path, { form }),
  bytes: async (path) => new Uint8Array(await (await call('GET', path, { raw: true })).arrayBuffer()),
}
