// What a reviewer does with the manager, in a real browser.
import { test, expect } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'

const SHOTS = new URL('../test-results/shots/', import.meta.url).pathname
const FILES = new URL('../test-results/files/', import.meta.url).pathname
const PASSWORD = 'muestra-2026-demo'

test.beforeAll(() => {
  mkdirSync(SHOTS, { recursive: true })
  mkdirSync(FILES, { recursive: true })
  // Sample PDFs made by the same builder as the sample package.
  execFileSync('../.venv/bin/python', ['-c', `
import sys
sys.path.insert(0, '../format/samples')
import build_sample
open(sys.argv[1] + 'formulario.pdf', 'wb').write(build_sample.pdf('Formulario de inscripción', ['La actividad se ejerce en la casa habitación.']))
open(sys.argv[1] + 'informe.pdf', 'wb').write(build_sample.pdf('Informe de la unidad de rentas', ['Se revisó el formulario.']))
`, FILES])
})

async function login(page, username) {
  await page.goto('/ingresar')
  await page.getByTestId(`sample-${username}`).click()
  await page.getByTestId('enter').click()
  await expect(page.getByTestId('user-name')).toBeVisible()
  await expect(page).not.toHaveURL(/ingresar/)
}

async function choose(page, testId, option) {
  await page.getByTestId(testId).click()
  await page.getByRole('option', { name: option, exact: true }).click()
}

async function addDocument(page, { title, file, type, signature }) {
  await page.getByTestId('add-document').click()
  await page.locator('input[name=title]').fill(title)
  if (type) await choose(page, 'document-type', type)
  if (signature) await choose(page, 'required-signature', signature)
  await page.locator('input[type=file]').setInputFiles(FILES + file)
  await page.getByTestId('save-document').click()
  await expect(page.getByText(title).first()).toBeVisible()
}

test('an official works a case file from creation to signature', async ({ page }) => {
  await login(page, 'carla')
  await page.screenshot({ path: SHOTS + '01-case-files.png' })

  await page.getByTestId('new-case-file').click()
  await page.locator('input[name=subject]').fill('Patente de microempresa familiar para panadería')
  await page.getByTestId('concern-SIM-0000001').click()
  await page.screenshot({ path: SHOTS + '02-new-case-file.png' })
  await page.getByTestId('create').click()
  await expect(page.getByTestId('case-file-subject')).toHaveText(/panadería/)
  await expect(page.getByText('Registrado en el nodo')).toBeVisible()

  // The requirements, before and after the form arrives.
  await page.getByTestId('tab-checklist').click()
  await expect(page.getByTestId('requirement-state-R1')).toHaveText('Falta')
  await expect(page.getByTestId('requirement-R1')).toContainText('Individualización del microempresario')
  await page.getByTestId('tab-documents').click()
  await addDocument(page, { title: 'Formulario de inscripción y declaración jurada', file: 'formulario.pdf' })
  await page.getByTestId('tab-checklist').click()
  await expect(page.getByTestId('requirement-state-R1')).toHaveText('Cumplido')
  await expect(page.getByTestId('requirement-state-R3')).toHaveText('Por confirmar')
  await page.getByTestId('not-applies-R3').click()
  await expect(page.getByTestId('requirement-state-R3')).toHaveText('No aplica')
  await page.screenshot({ path: SHOTS + '03-checklist.png', fullPage: true })

  // A report that needs a simple signature: place the mark, freeze, sign.
  await page.getByTestId('tab-documents').click()
  await addDocument(page, { title: 'Informe de la unidad de rentas', file: 'informe.pdf', type: 'Informe', signature: 'Firma simple' })
  await page.getByTestId('to-signature').click()
  await expect(page.getByTestId('pdf-page-1')).toBeVisible()
  await choose(page, 'signer-select', 'Carla Méndez Inventada')
  await page.getByTestId('add-signer').click()
  await page.getByTestId('pdf-page-1').click({ position: { x: 300, y: 600 } })
  await page.screenshot({ path: SHOTS + '04-place-mark.png' })
  await page.getByTestId('put-to-signature').click()
  await expect(page.getByTestId('document-state')).toHaveText('En firma')
  await page.getByTestId('sign').click()
  await expect(page.getByTestId('document-state')).toHaveText('Firmado')
  await page.waitForTimeout(800)
  await page.screenshot({ path: SHOTS + '05-signed.png' })

  // The registers show every read, in the reader's name.
  await page.getByRole('button', { name: 'Volver' }).click()
  await page.getByTestId('tab-registers').click()
  await expect(page.getByTestId('access-1')).toContainText('Carla Méndez Inventada')
  await expect(page.getByText('cadena íntegra').first()).toBeVisible()
  await expect(page.getByText('Coincide con lo anclado en el nodo')).toBeVisible()
  await page.screenshot({ path: SHOTS + '06-registers.png', fullPage: true })

  // The package can be downloaded.
  const download = page.waitForEvent('download')
  await page.getByTestId('export').click()
  expect((await download).suggestedFilename()).toMatch(/\.zip$/)
})

test('procedures show the legal text and what a person must publish', async ({ page }) => {
  await login(page, 'carla')
  await page.goto('/procedimientos')
  await page.getByTestId('version-MUESTRA-MEF-001-1').click()
  await expect(page.getByTestId('procedure-detail')).toContainText('cita verificada palabra por palabra')
  await page.getByTestId('source-decreto-102-2002').click()
  await expect(page.getByText('Artículo 3.-')).toBeVisible()
  await page.screenshot({ path: SHOTS + '07-procedures.png' })
})

test('an official gets a connection code once', async ({ page }) => {
  await login(page, 'carla')
  await page.goto('/asistente')
  await expect(page.getByTestId('connector-url')).toContainText('/mcp')
  await page.locator('input[name=connection-name]').fill('Asistente de prueba')
  await page.getByTestId('create-code').click()
  await expect(page.getByTestId('connection-code')).toContainText('cfk_')
  await page.screenshot({ path: SHOTS + '08-connector.png', fullPage: true })
  await page.reload()
  await expect(page.getByTestId('connection-code')).toHaveCount(0)
  await expect(page.getByText('Asistente de prueba')).toBeVisible()
})

test('the administrator manages the body and reads no case file', async ({ page }) => {
  await login(page, 'admin')
  // each section of the administration is its own place in the menu
  await expect(page).toHaveURL(/administracion\/usuarios$/)
  await expect(page.getByTestId('new-user')).toBeVisible()
  await page.screenshot({ path: SHOTS + '09-admin.png', fullPage: true })
  for (const [place, title] of [['procedimientos', 'Procedimientos'], ['unidades', 'Unidades'], ['asistentes', 'Conexión de asistentes (MCP)'], ['bitacora', 'Bitácora de administración'], ['usuarios', 'Usuarios']]) {
    await page.getByTestId(`nav-${place}`).click()
    await expect(page).toHaveURL(new RegExp(`administracion/${place}$`))
    await expect(page.getByTestId('admin-section')).toHaveText(title)
  }
  await expect(page.getByTestId('new-user')).toBeVisible()
  await expect(page.getByTestId('connector-switch')).toHaveCount(0)
  // the screens of case files are not for this role, and neither is the interface behind them
  await page.goto('/expedientes')
  await expect(page).toHaveURL(/administracion\/usuarios$/)
  const answer = await page.request.get('/api/case-files', { headers: { 'X-Requested-With': 'casefile' } })
  expect(answer.status()).toBe(403)
})

test('an official of another unit does not see the case file', async ({ page }) => {
  await login(page, 'olga')
  await expect(page.getByText('No hay expedientes en sus unidades.')).toBeVisible()
})

test('the tour opens and names what is simulated', async ({ page }) => {
  await page.goto('/ingresar')
  await expect(page.getByTestId('tour-step-1')).toBeVisible()
  await page.getByTestId('tour-step-4').click()
  await expect(page.getByText('La firma avanzada se muestra pero no está conectada.')).toBeVisible()
  await page.screenshot({ path: SHOTS + '10-tour.png' })
})

test('the administrator edits a procedure in a form that shows everything stored', async ({ page }) => {
  await login(page, 'admin')
  await page.getByTestId('nav-procedimientos').click()
  await page.getByTestId('edit-procedure-MUESTRA-MEF-001').click()
  await expect(page.getByTestId('requirement-3')).toBeVisible()
  await expect(page.getByTestId('requirement-4')).toHaveCount(0)
  await expect(page.getByTestId('step-3')).toBeVisible()
  await expect(page.getByTestId('forbidden-2')).toBeVisible()
  await expect(page.getByTestId('gap-2')).toBeVisible()
  await expect(page.locator('input[name=codigo]')).toHaveValue('MUESTRA-MEF-001')
  await expect(page.locator('input[name=requisitos-1-nombre]')).toHaveValue('Declaración jurada simple')
  // the legal sources loaded in the system can be read from the form
  await expect(page.getByTestId('editor-sources')).toContainText('Decreto 102 de 2002')
  await page.getByTestId('read-source-decreto-102-2002').click()
  await expect(page.getByTestId('source-text')).toContainText('Artículo 3.-')
  // the key closes the text once the dialog has taken the focus; on a slow
  // machine one press can arrive before that, so it is pressed until it closes
  await expect(async () => {
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('source-text')).toHaveCount(0, { timeout: 1000 })
  }).toPass({ timeout: 15000 })
  await page.screenshot({ path: SHOTS + '12-procedure-editor.png', fullPage: true })

  // a quote that is not in the legal text is marked where it is, and nothing is saved
  const quote = page.locator('textarea[name=requisitos-1-cita-texto]')
  const original = await quote.inputValue()
  await quote.fill('Una declaración jurada ante notario')
  await page.getByTestId('save-draft').click()
  await expect(page.getByTestId('requirement-1')).toContainText('no aparece palabra por palabra')
  await page.waitForTimeout(500)
  await page.getByTestId('requirement-1').screenshot({ path: SHOTS + '13-procedure-editor-problem.png' })
  await quote.fill(original)

  // a requirement can say in which step it is asked for; the step shows it
  await choose(page, 'requisitos-3-paso', 'P2 · Inscribir en el registro de microempresas familiares')
  await expect(page.getByTestId('step-1-requirements')).toContainText('R4')
  await page.locator('input[name=pasos-1-id]').fill('P2b')
  await expect(page.getByTestId('step-1-requirements')).toContainText('R4')

  // every field is in the file that will be stored
  await page.locator('input[name=pasos-0-plazo]').fill('El mismo día')
  await page.getByTestId('as-data').click()
  await expect(page.getByTestId('as-data-text')).toContainText('"plazo": "El mismo día"')
  await expect(page.getByTestId('as-data-text')).toContainText('"paso": "P2b"')

  await page.getByTestId('save-publish').click()
  await expect(page).toHaveURL(/administracion\/procedimientos$/)
  await expect(page.getByTestId('procedure-MUESTRA-MEF-001')).not.toContainText('Publicada: versión 1 ')
  await page.getByTestId('nav-bitacora').click()
  await expect(page.getByText('Publicar procedimiento').first()).toBeVisible()
})

test('deleting or replacing a legal source clears the quotes that used it and blocks saving', async ({ page }) => {
  await login(page, 'admin')
  await page.getByTestId('nav-procedimientos').click()
  await page.getByTestId('edit-procedure-MUESTRA-MEF-001').click()
  await expect(page.getByTestId('editor-source-dl-3063-1979')).toContainText('citada por la versión publicada de: Patente de microempresa familiar')
  await expect(page.getByTestId('save-draft')).toBeEnabled()

  // replace: the one quote that is not in the new text loses its source
  await page.getByTestId('replace-source-decreto-102-2002').click()
  const text = page.locator('textarea[name=source-text]')
  const original = await text.inputValue()
  await text.fill(original.replace('declaración jurada simple', 'declaración jurada ante notario'))
  await page.getByTestId('save-source').click()
  await expect(page.getByTestId('notice')).toContainText('1 citas ya no aparecen')
  await expect(page.getByTestId('requirement-1')).toContainText('fue eliminada o reemplazada')
  await expect(page.getByTestId('requirement-0')).not.toContainText('fue eliminada o reemplazada')
  await expect(page.locator('textarea[name=requisitos-1-cita-texto]')).toHaveValue(/declaración jurada simple/)
  await expect(page.getByTestId('incomplete')).toContainText('1 citas no tienen fuente legal')
  await expect(page.getByTestId('save-draft')).toBeDisabled()
  await expect(page.getByTestId('save-publish')).toBeDisabled()

  // delete: the two prohibitions that quoted the other source lose theirs
  await page.getByTestId('remove-source-dl-3063-1979').click()
  await expect(page.getByText('En este formulario, 2 citas usan esta fuente')).toBeVisible()
  await page.getByTestId('confirm-remove-source').click()
  await expect(page.getByTestId('editor-source-dl-3063-1979')).toHaveCount(0)
  await expect(page.getByTestId('forbidden-1')).toContainText('fue eliminada o reemplazada')
  await expect(page.getByTestId('incomplete')).toContainText('3 citas no tienen fuente legal')
  await page.screenshot({ path: SHOTS + '14-source-removed.png', fullPage: true })

  // the published version is not changed: it is flagged, for the administrator and the official
  await page.goto('/administracion/bitacora')
  await expect(page.getByText('Eliminar fuente legal').first()).toBeVisible()
  await page.getByTestId('nav-procedimientos').click()
  await expect(page.getByTestId('stale-MUESTRA-MEF-001')).toContainText('3 citas por revisar')

  // opened again, the form starts with those quotes without source and cannot be saved
  await page.getByTestId('edit-procedure-MUESTRA-MEF-001').click()
  await expect(page.getByTestId('incomplete')).toContainText('3 citas no tienen fuente legal')
  await expect(page.getByTestId('save-publish')).toBeDisabled()

  // put things back: the text of the first source, and the second one added again
  await page.getByTestId('replace-source-decreto-102-2002').click()
  await page.locator('textarea[name=source-text]').fill(original)
  await page.getByTestId('save-source').click()
  await expect(page.getByTestId('notice')).toContainText('Fuente legal reemplazada')
})

test('a person who enters after another kind of user does not land on that user\'s screen', async ({ page }) => {
  // T18: the administrator leaves from one of their screens, an official enters
  await login(page, 'admin')
  await page.getByTestId('nav-unidades').click()
  await expect(page.getByTestId('admin-section')).toHaveText('Unidades')
  await page.getByRole('button', { name: 'Salir' }).click()
  await login(page, 'carla')
  await expect(page).toHaveURL(/\/expedientes$/)
  await expect(page.getByTestId('new-case-file')).toBeVisible()
  // and an address of the other role, typed or kept by the browser, leads home
  await page.goto('/administracion/unidades')
  await expect(page).toHaveURL(/\/expedientes$/)
  await page.getByRole('button', { name: 'Salir' }).click()
  await page.goto('/ingresar?next=/expedientes')
  await page.getByTestId('sample-admin').click()
  await page.getByTestId('enter').click()
  await expect(page).toHaveURL(/administracion\/usuarios$/)
})

test('leaving works after the session has ended on the server', async ({ page, context }) => {
  await login(page, 'carla')
  // what the server sees after eight hours; the language the person chose is another cookie and stays
  // The session is ended only when the screen has finished loading. A request
  // still under way would find it ended and send the person to sign in before
  // the click, and the button would no longer be there (seen on a slow machine);
  // if that happens anyway, the screen is already where the click would take it.
  const forget = async () => {
    await page.waitForLoadState('networkidle')
    await context.clearCookies({ name: /^(?!lang$)/ })
  }
  await forget()
  await page.getByRole('button', { name: 'Salir' }).click({ timeout: 10000 }).catch(() => {})
  await expect(page).toHaveURL(/\/ingresar/)
  // and any other action on an ended session sends the person to sign in again
  await login(page, 'carla')
  await forget()
  await page.getByRole('link', { name: 'Procedimientos' }).click({ timeout: 10000 }).catch(() => {})
  await expect(page).toHaveURL(/\/ingresar/)
  await expect(page.getByTestId('notice')).toContainText('Debe iniciar sesión')
})

test('a case file created before the procedures arrive still gets its procedure', async ({ page }) => {
  // The list of procedures answers late, as on a slow host (T23).
  await page.route('**/api/procedures', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 2500))
    await route.continue()
  })
  await page.goto('/ingresar')
  await page.getByTestId('sample-carla').click()
  await page.getByTestId('enter').click()
  await page.getByTestId('new-case-file').click()
  await page.locator('input[name=subject]').fill('Patente pedida antes de que llegue la lista')
  await page.getByTestId('concern-SIM-0000001').click()
  await page.getByTestId('create').click()
  await expect(page.getByTestId('case-file-subject')).toHaveText(/antes de que llegue/)
  await page.getByTestId('tab-checklist').click()
  await expect(page.getByTestId('requirement-R1')).toBeVisible()
})
