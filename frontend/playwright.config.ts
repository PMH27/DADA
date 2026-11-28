import { resolve } from "node:path";

import { defineConfig } from "@playwright/test";

const root = resolve(import.meta.dirname, "..");
const py = resolve(root, "backend", ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const API_PORT = 8100;
const WEB_PORT = 5180;

/**
 * E2E en mode demo sobre els ports de DADA (8100/5180) amb una BD pròpia (data/e2e.db).
 * Usa el navegador ja instal·lat (Edge o Chrome via `channel`): no descarrega cap binari.
 *   npm run e2e                       # Edge (per defecte)
 *   E2E_CHANNEL=chrome npm run e2e
 *   E2E_EXECUTABLE=/camí/al/chromium npm run e2e   # un binari concret (p. ex. contenidors amb Chromium preinstal·lat)
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  expect: { timeout: 8_000 },
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    ...(process.env.E2E_EXECUTABLE
      ? { launchOptions: { executablePath: process.env.E2E_EXECUTABLE } }
      : { channel: process.env.E2E_CHANNEL ?? "msedge" }),
    trace: "retain-on-failure",
    viewport: { width: 1280, height: 900 },
  },
  webServer: [
    {
      command: `"${py}" -m uvicorn dada.main:app --app-dir src --host 127.0.0.1 --port ${API_PORT}`,
      cwd: resolve(root, "backend"),
      env: {
        DADA_MODE: "demo",
        DATABASE_URL: `sqlite:///${resolve(root, "data", "e2e.db").replaceAll("\\", "/")}`,
        CACHE_DIR: resolve(root, "data", "cache-e2e"),
      },
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run dev -- --port ${WEB_PORT} --strictPort`,
      env: { DADA_API_URL: `http://127.0.0.1:${API_PORT}` },
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
