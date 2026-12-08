import { defineConfig } from "@playwright/test";

// Runs against a stack that is already up (`make dev` or `make up`). It uses the
// Chrome installed on the machine, so no browser is downloaded.
export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: process.env.BASE_URL ?? "http://127.0.0.1:3000",
    channel: "chrome",
    // For a local run against the demo stack, whose certificate is Caddy's own.
    ignoreHTTPSErrors: process.env.IGNORE_HTTPS_ERRORS === "1",
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
  },
  outputDir: "e2e/.output",
});
