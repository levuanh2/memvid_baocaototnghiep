// V9.3 final QA: the fixture suite on Firefox and WebKit (owner approved the browser downloads).
// Same harness, server and specs as playwright.fixture.config.js; only the projects differ.
import { defineConfig, devices } from "@playwright/test";
import base from "./playwright.fixture.config.js";

export default defineConfig({
  ...base,
  projects: [
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
});
