// Every string a person reads comes from a locale file, one per language.
// The language is the person's choice, kept in the `lang` cookie: the manager's
// server reads the same cookie for its messages and its own pages, and so do
// the node and the second system of the demonstration. Changing it reloads
// the page, so that everything on screen is in one language.
import es from './locale/es-CL.json'
import en from './locale/en.json'

const LOCALES = { en: { strings: en, tag: 'en', dates: 'en-GB' }, es: { strings: es, tag: 'es-CL', dates: 'es-CL' } }
export const LANGUAGES = Object.keys(LOCALES)
const DEFAULT = 'en'

function chosen() {
  const found = document.cookie.split('; ').find((part) => part.startsWith('lang='))
  const value = found && found.slice(5)
  return value in LOCALES ? value : DEFAULT
}
export const language = typeof document === 'undefined' ? DEFAULT : chosen()
const { strings, tag, dates } = LOCALES[language]
if (typeof document !== 'undefined') document.documentElement.lang = tag

export function setLanguage(value) {
  if (!(value in LOCALES) || value === language) return
  document.cookie = `lang=${value}; path=/; max-age=31536000; samesite=lax`
  window.location.reload()
}

export function t(key, values = {}) {
  const text = key.split('.').reduce((node, part) => (node == null ? node : node[part]), strings)
  if (typeof text !== 'string') return key
  return text.replace(/\{(\w+)\}/g, (_, name) => (name in values ? values[name] : `{${name}}`))
}

export function list(key) {
  const node = key.split('.').reduce((n, part) => (n == null ? n : n[part]), strings)
  return Array.isArray(node) ? node : []
}

export function when(iso) {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString(dates, { dateStyle: 'short', timeStyle: 'short' })
}
