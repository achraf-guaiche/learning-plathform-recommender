import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  // Fail rather than retry: a test that passes only sometimes must be fixed.
  retries: 0,
  workers: 3,
  timeout: 60_000,
  reporter: [['list'], ['html', { open: 'never', outputFolder: '/tmp/playwright-report' }]],
  outputDir: '/tmp/test-results',
  use: {
    // localhost: the browser keeps secure cookies only there without https.
    baseURL: 'http://localhost:8080',
    trace: 'retain-on-failure',
  },
})
