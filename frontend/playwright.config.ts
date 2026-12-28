import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:8000',
    channel: process.env.PW_CHANNEL || undefined,
  },
  webServer: {
    command: 'python -m uvicorn memory_intel.api.app:app --app-dir ../src --host 127.0.0.1 --port 8000',
    url: 'http://127.0.0.1:8000/api/health',
    reuseExistingServer: false,
  },
});
