import { defineConfig, devices } from 'playwright/test'

export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  retries: 0,
  use: {
    baseURL: 'http://127.0.0.1:51931',
    trace: 'retain-on-failure',
    screenshot: 'on'
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Desktop Chrome'], viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true } }
  ],
  webServer: {
    command: 'npm run dev -- --port 51931',
    url: 'http://127.0.0.1:51931',
    reuseExistingServer: false,
    timeout: 30_000
  }
})
