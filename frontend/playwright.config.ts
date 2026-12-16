import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { defineConfig } from '@playwright/test'

process.env.DOCLAB_TEST_DATA ||= mkdtempSync(join(tmpdir(), 'doclab-e2e-'))

const production = process.env.DOCLAB_E2E_PRODUCTION === '1'
const supported = ['chromium', 'firefox', 'webkit'] as const
const browsers = (process.env.DOCLAB_E2E_BROWSERS || 'chromium').split(',')
if (browsers.some((browser) => !supported.includes(browser as typeof supported[number]))) {
  throw new Error('Use chromium, firefox, or webkit in DOCLAB_E2E_BROWSERS.')
}

export default defineConfig({
  testDir: './tests',
  globalTeardown: './tests/teardown.ts',
  testMatch: '**/*.spec.ts',
  workers: 1,
  projects: browsers.map((name) => ({
    name,
    use: {
      browserName: name as typeof supported[number],
      launchOptions: { executablePath: process.env[`DOCLAB_TEST_${name.toUpperCase()}`] },
    },
  })),
  use: {
    baseURL: `http://127.0.0.1:${production ? 8005 : 5175}`,
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: 'uv run python tests/model_fixture.py 9005',
      cwd: '../backend',
      url: 'http://127.0.0.1:9005/health',
    },
    {
      command: 'uv run uvicorn doclab.main:app --host 127.0.0.1 --port 8005',
      cwd: '../backend',
      env: {
        DOCLAB_DATA_DIR: process.env.DOCLAB_TEST_DATA,
        DOCLAB_WORKSPACE_MODE: 'browser',
        DOCLAB_STATIC_DIR: production ? resolve('dist') : '',
        DOCLAB_AI_BASE_URL: 'http://127.0.0.1:9005/v1',
        DOCLAB_AI_MODEL: 'doclab-test-model',
        DOCLAB_AI_API_KEY: 'doclab-test-only',
      },
      url: 'http://127.0.0.1:8005/api/health',
    },
    ...production ? [] : [{
      command: 'npm run dev -- --host 127.0.0.1 --port 5175 --strictPort --bypass-lock',
      env: { DOCLAB_API_URL: 'http://127.0.0.1:8005' },
      url: 'http://127.0.0.1:5175',
    }],
  ],
})
