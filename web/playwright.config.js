import { defineConfig } from '@playwright/test'

// The browser tests run against the whole demonstration: four services
// started on their own ports with a scratch data folder.
// E2E_PORT_BASE points the tests at services that already run (a container,
// a host) instead of starting them here.
// E2E_MANAGER_URL (with E2E_NODE_URL and E2E_SECOND_URL) points them at
// services behind public names, over HTTPS.
const EXTERNAL = process.env.E2E_PORT_BASE || process.env.E2E_MANAGER_URL
const BASE = Number(process.env.E2E_PORT_BASE || 18400)
process.env.E2E_PORT_BASE = String(BASE)
const VAR = new URL('./test-results/var', import.meta.url).pathname
const PY = '../.venv/bin/python ../scripts/demo.py'

export default defineConfig({
  testDir: './e2e',
  timeout: 120000,
  workers: 1,
  // On the CI machine, which is slower, a test that fails is run again up to
  // twice; the report still marks it as flaky. Locally a failure is a failure.
  retries: process.env.CI ? 2 : 0,
  outputDir: './test-results/out',
  use: { testIdAttribute: 'data-test', baseURL: process.env.E2E_MANAGER_URL || `http://127.0.0.1:${BASE}`, ignoreHTTPSErrors: process.env.E2E_INSECURE_TLS === '1', locale: 'es-CL', viewport: { width: 1440, height: 900 }, screenshot: 'only-on-failure',
    // The specs assert the Spanish texts; language.spec.js starts without a choice, as a reviewer does.
    storageState: { cookies: [{ name: 'lang', value: 'es', domain: '127.0.0.1', path: '/', expires: -1, httpOnly: false, secure: false, sameSite: 'Lax' }], origins: [] } },
  webServer: EXTERNAL ? undefined : {
    command: `rm -rf ${VAR} && ${PY} setup && ${PY} run`,
    // The demonstration opens in English whatever the caller's environment says
    // (run_tests.sh sets Spanish for the Python suites).
    env: { VAR_DIR: VAR, DEMO_PORT_BASE: String(BASE), DJANGO_DEBUG: '1', DEFAULT_LANGUAGE: 'en' },
    url: `http://127.0.0.1:${BASE}/healthz`,
    reuseExistingServer: false,
    timeout: 120000,
  },
  metadata: { ports: { manager: BASE, node: BASE + 1, signing: BASE + 2, second: BASE + 3 } },
})
