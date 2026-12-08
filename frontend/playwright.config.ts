import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig } from '@playwright/test'

process.env.DOCLAB_TEST_DATA ||= mkdtempSync(join(tmpdir(), 'doclab-e2e-'))

export default defineConfig({
  testDir: './tests',
  globalTeardown: './tests/teardown.ts',
  testMatch: '**/*.spec.ts',
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5175',
    launchOptions: { executablePath: process.env.DOCLAB_TEST_CHROMIUM },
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
        DOCLAB_AI_BASE_URL: 'http://127.0.0.1:9005/v1',
        DOCLAB_AI_MODEL: 'doclab-test-model',
        DOCLAB_AI_API_KEY: 'doclab-test-only',
      },
      url: 'http://127.0.0.1:8005/api/health',
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --port 5175 --strictPort --bypass-lock',
      env: { DOCLAB_API_URL: 'http://127.0.0.1:8005' },
      url: 'http://127.0.0.1:5175',
    },
  ],
})
