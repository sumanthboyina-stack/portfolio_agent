import { defineConfig, devices } from '@playwright/test';

// The dev stack: the real API + a stub identity provider (scripts/dev_stack.py) and the Vite dev server that proxies /api to it.
export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: 'http://localhost:5173', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: '../.venv/bin/python ../scripts/dev_stack.py',
      url: 'http://127.0.0.1:8000/api/v1/health',
      reuseExistingServer: !process.env['CI'],
      timeout: 60_000,
    },
    { command: 'npm run dev', url: 'http://localhost:5173', reuseExistingServer: !process.env['CI'], timeout: 60_000 },
  ],
});
