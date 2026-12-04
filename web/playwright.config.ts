import { defineConfig, devices } from "@playwright/test";

// A port other than the usual preview ports, and no reuse of a running server:
// another project's preview listening on the same port would be tested
// instead of this site.
const PREVIEW_PORT = 4318;

export default defineConfig({
  testDir: "e2e/tests",
  testMatch: ["**/*.test.ts"],
  fullyParallel: false,
  forbidOnly: Boolean(process.env["CI"]),
  retries: process.env["CI"] ? 2 : 0,
  reporter: "list",
  use: {
    baseURL: `http://localhost:${String(PREVIEW_PORT)}`,
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "bun run build:e2e && bun run preview",
    url: `http://localhost:${String(PREVIEW_PORT)}`,
    reuseExistingServer: false,
  },
});
