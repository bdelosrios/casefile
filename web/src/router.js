import { createRouter, createWebHistory } from 'vue-router'
import { session, load } from './session'

const routes = [
  { path: '/ingresar', name: 'login', component: () => import('./views/Login.vue'), meta: { open: true } },
  { path: '/', name: 'home', redirect: () => (session.user && session.user.role === 'admin' ? '/administracion' : '/expedientes') },
  { path: '/expedientes', name: 'case-files', meta: { role: 'official' }, component: () => import('./views/CaseFiles.vue') },
  { path: '/expedientes/:uid', name: 'case-file', meta: { role: 'official' }, component: () => import('./views/CaseFile.vue'), props: true },
  { path: '/expedientes/:uid/firma/:document', name: 'sign', meta: { role: 'official' }, component: () => import('./views/Signature.vue'), props: true },
  { path: '/procedimientos', name: 'procedures', meta: { role: 'official' }, component: () => import('./views/Procedures.vue') },
  { path: '/asistente', name: 'connector', meta: { role: 'official' }, component: () => import('./views/Connector.vue') },
  { path: '/administracion', redirect: '/administracion/usuarios' },
  { path: '/administracion/:section(usuarios|procedimientos|unidades|asistentes|bitacora)', name: 'admin', meta: { role: 'admin' }, component: () => import('./views/Admin.vue'), props: true },
  { path: '/administracion/procedimientos/nuevo', name: 'procedure-new', meta: { role: 'admin' }, component: () => import('./views/ProcedureEditor.vue') },
  { path: '/administracion/procedimientos/:code', name: 'procedure-edit', meta: { role: 'admin' }, component: () => import('./views/ProcedureEditor.vue'), props: true },
  { path: '/:rest(.*)*', redirect: '/' },
]

export const router = createRouter({ history: createWebHistory('/'), routes })

router.beforeEach(async (to) => {
  if (!session.loaded) await load().catch(() => null)
  if (!to.meta.open && !session.user) return { name: 'login', query: { next: to.fullPath } }
  if (to.name === 'login' && session.user) return '/'
  // A screen belongs to one role. An address of the other role, whether typed,
  // kept by the browser or carried over from the person who was here before,
  // leads to the home of whoever is here now.
  if (to.meta.role && session.user.role !== to.meta.role) return '/'
  return true
})
