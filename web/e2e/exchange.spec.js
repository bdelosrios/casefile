// Two bodies with different software exchange a document through the node,
// and the person it concerns sees it all from the node's desk.
import { test, expect } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'

const SHOTS = new URL('../test-results/shots/', import.meta.url).pathname
const FILES = new URL('../test-results/files/', import.meta.url).pathname
const BASE = Number(process.env.E2E_PORT_BASE || 18400)
const NODE = process.env.E2E_NODE_URL || `http://127.0.0.1:${BASE + 1}`
const SECOND = process.env.E2E_SECOND_URL || `http://127.0.0.1:${BASE + 3}`
const SUBJECT = 'Patente para amasandería en casa habitación'

test.beforeAll(() => {
  mkdirSync(SHOTS, { recursive: true })
  mkdirSync(FILES, { recursive: true })
  execFileSync('../.venv/bin/python', ['-c', `
import sys
sys.path.insert(0, '../format/samples')
import build_sample
open(sys.argv[1] + 'formulario2.pdf', 'wb').write(build_sample.pdf('Formulario de inscripción', ['Elaboración de pan en la casa habitación.']))
`, FILES])
})

test('a request travels through the node and the resident sees who read', async ({ page, context }) => {
  // The municipality: a case file for Rosa, with her form, and a request to the health authority.
  await page.goto('/ingresar')
  await page.getByTestId('sample-carla').click()
  await page.getByTestId('enter').click()
  await page.getByTestId('new-case-file').click()
  await page.locator('input[name=subject]').fill(SUBJECT)
  await page.getByTestId('concern-SIM-0000001').click()
  await page.getByTestId('create').click()
  await expect(page.getByTestId('case-file-subject')).toHaveText(SUBJECT)
  const caseUrl = page.url()
  await page.getByTestId('add-document').click()
  await page.locator('input[name=title]').fill('Formulario de inscripción')
  await page.locator('input[type=file]').setInputFiles(FILES + 'formulario2.pdf')
  await page.getByTestId('save-document').click()
  await expect(page.getByTestId('document-1')).toBeVisible()

  await page.getByTestId('tab-requests').click()
  await page.getByTestId('ask').click()
  await page.locator('input[name=what]').fill('Informe sanitario para elaboración de alimentos')
  await page.locator('input[name=purpose]').fill('Patente de microempresa familiar')
  await page.screenshot({ path: SHOTS + '11-ask.png' })
  await page.getByTestId('send-request').click()
  await expect(page.getByText('Enviada', { exact: true })).toBeVisible()

  // The health authority, in its own system: reads, checks and answers.
  const second = await context.newPage()
  await second.goto(SECOND)
  await second.locator('#username').fill('pedro')
  await second.locator('#password').fill('muestra-2026-demo')
  await second.getByTestId('second-enter').click()
  await expect(second.getByTestId('second-user')).toHaveText('Pedro Rojas Inventado')
  await second.getByTestId('second-open-open').first().click()
  await second.getByTestId('second-read').first().click()
  await expect(second.getByTestId('second-case')).toContainText('Coincide con el índice del expediente')
  await second.locator('#report-title').fill('Informe sanitario')
  await second.locator('#report-text').fill('La elaboración de pan en la casa habitación cumple las condiciones revisadas.')
  await second.screenshot({ path: SHOTS + '12-second-system.png', fullPage: true })
  await second.getByTestId('second-send').click()
  await expect(second.getByTestId('second-result')).toContainText('Informe enviado', { timeout: 30000 })

  // Back in the municipality: the report is in the case file, signed, with its own identity.
  await page.goto(caseUrl)
  await expect(page.getByTestId('document-2')).toContainText('Informe sanitario')
  await expect(page.getByTestId('document-2')).toContainText('Firmado')
  await expect(page.getByTestId('document-2')).toContainText('Recibido de otro organismo')
  await page.getByTestId('tab-checklist').click()
  await expect(page.getByTestId('requirement-state-R4')).toHaveText('Cumplido')
  await page.getByTestId('tab-requests').click()
  await expect(page.getByText('Respondida', { exact: true })).toBeVisible()
  await page.getByTestId('tab-registers').click()
  await expect(page.getByText('Pedro Rojas Inventado').first()).toBeVisible()
  await page.screenshot({ path: SHOTS + '13-after-exchange.png', fullPage: true })

  // Rosa, at the node: her case files wherever they are, and who asked to see them.
  const desk = await context.newPage()
  await desk.goto(NODE)
  await desk.locator('#identifier').fill('SIM-0000001')
  await desk.locator('#password').fill('muestra-2026-demo')
  await desk.getByTestId('resident-enter').click()
  await expect(desk.getByTestId('resident-name')).toHaveText('Rosa Fuentes Inventada')
  await expect(desk.getByTestId('resident-case-files')).toContainText('Patente de microempresa familiar')
  await expect(desk.getByTestId('resident-accesses')).toContainText('Autoridad Sanitaria de Ejemplo')
  await expect(desk.getByTestId('resident-accesses')).toContainText('Pedro Rojas Inventado')
  await desk.screenshot({ path: SHOTS + '14-resident-desk.png', fullPage: true })
  const popup = context.waitForEvent('page')
  await desk.getByTestId('resident-open').first().click()
  await (await popup).close()

  // Her own read is in the municipality's access register too.
  await page.reload()
  await page.getByTestId('tab-registers').click()
  await expect(page.getByText('persona interesada').first()).toBeVisible()
})

test('the node validates a package and names what was altered', async ({ page, request }) => {
  await page.goto('/ingresar')
  await page.getByTestId('sample-carla').click()
  await page.getByTestId('enter').click()
  await page.locator('tbody tr').first().click()
  const download = page.waitForEvent('download')
  await page.getByTestId('export').click()
  const path = FILES + 'paquete.zip'
  await (await download).saveAs(path)
  await page.goto(NODE)
  await page.locator('#package').setInputFiles(path)
  await page.getByTestId('validate').click()
  await expect(page.getByTestId('verdict')).toContainText('cumple el formato')
  execFileSync('../.venv/bin/python', ['-c', `
import sys, zipfile, io
source = zipfile.ZipFile(sys.argv[1])
files = {i.filename: source.read(i) for i in source.infolist()}
name = next(n for n in files if n.startswith('documentos/'))
files[name] = files[name][:200] + bytes([files[name][200] ^ 1]) + files[name][201:]
with zipfile.ZipFile(sys.argv[2], 'w') as out:
    for n, d in files.items(): out.writestr(n, d)
`, path, FILES + 'alterado.zip'])
  await page.locator('#package').setInputFiles(FILES + 'alterado.zip')
  await page.getByTestId('validate').click()
  await expect(page.getByTestId('verdict')).toContainText('E10')
  await page.screenshot({ path: SHOTS + '15-validator.png', fullPage: true })
})
