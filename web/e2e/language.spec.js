// The demonstration opens in English and a person can change to Spanish and
// back from the top of every page. The choice is one cookie, so it follows the
// person to the node and to the second system.
import { test, expect } from '@playwright/test'

test.use({ storageState: { cookies: [], origins: [] } })
const SHOTS = new URL('../test-results/shots/', import.meta.url).pathname
const BASE = Number(process.env.E2E_PORT_BASE)

test('the screens open in English and change to Spanish and back', async ({ page }) => {
  await page.goto('/ingresar')
  await expect(page.getByRole('heading', { name: 'Sign in to the case-file manager' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await page.getByTestId('sample-carla').click()
  await page.getByTestId('enter').click()
  await expect(page.getByRole('heading', { name: 'Case files of my units' })).toBeVisible()
  await page.screenshot({ path: SHOTS + '16-english.png' })

  // a message of the server follows the language too
  const refused = await page.request.get('/api/admin/users', { headers: { 'X-Requested-With': 'casefile' } })
  expect((await refused.json()).message).toBe('This action belongs to the administrator of the body.')

  await page.getByTestId('language').click()
  await page.getByTestId('language-es').click()
  await expect(page.getByRole('heading', { name: 'Expedientes de mis unidades' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang', 'es-CL')
  await expect(page.getByTestId('user-name')).toBeVisible()   // still signed in
  const refusedEs = await page.request.get('/api/admin/users', { headers: { 'X-Requested-With': 'casefile' } })
  expect((await refusedEs.json()).message).toBe('Esta acción corresponde a quien administra el organismo.')

  // the choice follows the person to the other services and to the server's own pages
  await page.goto(`http://127.0.0.1:${BASE + 1}/`)
  await expect(page.getByRole('heading', { name: 'Nodo de intercambio de expedientes' })).toBeVisible()
  await page.getByRole('button', { name: 'English' }).click()
  await expect(page.getByRole('heading', { name: 'Case-file exchange node' })).toBeVisible()
  await page.goto(`http://127.0.0.1:${BASE + 3}/`)
  await expect(page.getByRole('heading', { name: 'Reports system' })).toBeVisible()
  await page.getByRole('button', { name: 'Español' }).click()
  await expect(page.getByRole('heading', { name: 'Sistema de informes' })).toBeVisible()

  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Expedientes de mis unidades' })).toBeVisible()
  await page.getByTestId('language').click()
  await page.getByTestId('language-en').click()
  await expect(page.getByRole('heading', { name: 'Case files of my units' })).toBeVisible()
})

test('the pages the server renders open in English and change language', async ({ page }) => {
  await page.goto('/entrar/?next=/')
  await expect(page.getByRole('heading', { name: 'Sign in to the case-file manager' })).toBeVisible()
  await page.getByRole('button', { name: 'Español' }).click()
  await expect(page.getByRole('heading', { name: 'Ingresar al gestor de expedientes' })).toBeVisible()
})
