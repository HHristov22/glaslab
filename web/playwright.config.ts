import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  workers: 1,
  use: {
    channel: "chromium",
    baseURL: "http://127.0.0.1:5190",
    launchOptions: { args: ["--use-fake-device-for-media-stream"] },
  },
});
