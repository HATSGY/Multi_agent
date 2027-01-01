import { defineConfig } from "@playwright/test";

// starts a throwaway API on SQLite and the built frontend, then drives a real browser
const api = "cd .. && rm -f e2e.db && alembic upgrade head && uvicorn app.api.main:app --port 8000";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 30_000 },
  use: {
    baseURL: "http://127.0.0.1:4173",
    trace: "retain-on-failure",
    // set CHROMIUM_PATH to use a browser already on the machine
    launchOptions: process.env.CHROMIUM_PATH
      ? { executablePath: process.env.CHROMIUM_PATH, args: ["--no-sandbox"] }
      : {},
  },
  webServer: [
    {
      command: api,
      url: "http://127.0.0.1:8000/health",
      env: {
        DATABASE_URL: "sqlite:///e2e.db",
        JWT_SECRET: "e2e-only-secret-that-is-long-enough-1234",
        ALLOW_REGISTRATION: "true",
        COOKIE_SECURE: "false",
        RUN_MODE: "inline",
        GEMINI_API_KEY: "",
        TAVILY_API_KEY: "",
        DATA_ENCRYPTION_KEY: "",
      },
    },
    { command: "npm run build && npx vite preview --host 127.0.0.1 --port 4173 --strictPort",
      url: "http://127.0.0.1:4173" },
  ],
});
