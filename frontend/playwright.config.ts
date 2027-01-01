import { existsSync } from 'node:fs';
import { defineConfig } from '@playwright/test';

// Local runs can reuse the isolated synthetic server without touching the preview.
const venv = process.platform === "win32" ? "../.venv/Scripts/python.exe" : "../.venv/bin/python";
const python = existsSync(venv) ? venv : "python";
const local = process.env.PW_LOCAL === "1";
const port = local ? 8108 : 8000;
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  use: {
    baseURL,
    channel: process.env.PW_CHANNEL || undefined,
  },
  webServer: {
    command: `"${python}" -m uvicorn memory_intel.api.app:app --app-dir ../src --host 127.0.0.1 --port ${port}`,
    url: `${baseURL}/api/health`,
    reuseExistingServer: local,
  },
});
