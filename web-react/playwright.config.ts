import { defineConfig, devices } from '@playwright/test';

// Ports are overridable so several checkouts / agents can run the dev stack side by side: WEB_PORT, API_PORT, IDP_PORT.
const WEB = process.env['WEB_PORT'] ?? '5173';
const API = process.env['API_PORT'] ?? '8000';

// The dev stack: the real API + a stub identity provider (scripts/dev_stack.py) and the Vite dev server that proxies /api to it.
export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: `http://localhost:${WEB}`, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: '../.venv/bin/python ../scripts/dev_stack.py',
      env: { WEB_ORIGIN: `http://localhost:${WEB}`, API_PORT: API, IDP_PORT: process.env['IDP_PORT'] ?? '9100' },
      url: `http://127.0.0.1:${API}/api/v1/health`,
      reuseExistingServer: !process.env['CI'],
      timeout: 60_000,
    },
    {
      command: 'npm run dev -- --host localhost',
      url: `http://localhost:${WEB}`,
      reuseExistingServer: !process.env['CI'],
      timeout: 60_000,
    },
  ],
});
