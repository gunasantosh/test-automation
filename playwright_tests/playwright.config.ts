import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,          // run sequentially so reports are per-test
  forbidOnly: !!process.env.CI,
  retries: 1,                    // 1 built-in retry for flaky React renders
  workers: 1,
  reporter: 'json',
  timeout: 90_000,               // 90s per test (generous for SPAs)
  use: {
    trace: 'on-first-retry',
    headless: true,
    actionTimeout: 15_000,       // 15s per action (React renders can be slow)
    navigationTimeout: 30_000,   // 30s for page navigations
    viewport: { width: 1280, height: 720 },
    // Wait for React hydration: prefer 'domcontentloaded' over 'networkidle'
    // Individual scripts can override per page.goto()
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], channel: 'chrome' },
    },
  ],
});
