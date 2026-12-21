// Scratch only: real local stack screenshots for the Adaptive E2/E3 evidence.
export default {
  testDir: ".",
  testMatch: /.*\.spec\.mjs/,
  timeout: 20 * 60_000,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:4173",
    viewport: { width: 1440, height: 900 },
    locale: "vi-VN",
    actionTimeout: 30_000,
  },
};
