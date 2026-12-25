import { test, expect } from "@playwright/test";
import type { SourceItem } from "../src/catalog";

const fixture: SourceItem = {
  id: "santa",
  name: "Дядо Коледа",
  description: "Дълбок, топъл глас с по-бавно темпо.",
  status: "available",
  source: "Димитър · CC0",
  license: "CC0",
  url: "https://github.com/OHF-Voice/voice-datasets",
  voice_id: null,
  reason: null,
  accepted: 0,
  seconds: 0,
  limit: 24,
  job_id: null,
  step: null,
  revision: null,
  preview: null,
};
const items: SourceItem[] = [
  fixture,
  {
    ...fixture,
    id: "elf",
    name: "Елф",
    description: "По-висок тон и ускорено темпо.",
    status: "completed",
    accepted: 24,
    seconds: 123.9,
    step: 6,
    voice_id: "elf_bg",
    job_id: "elf-test",
    revision: "elf_bg-v2",
    preview: "/api/library/elf/sample",
  },
  {
    ...fixture,
    id: "narrator",
    name: "Разказвач",
    description: "Равномерен, мек тембър.",
    status: "running",
    accepted: 20,
    seconds: 90,
    step: 3,
    voice_id: "story_bg",
    job_id: "story-test",
    preview: null,
  },
  {
    ...fixture,
    id: "blocked",
    name: "Глас за преглед",
    description: "Изчаква се разрешение за обучение.",
    status: "waiting",
    source: "Без корпус",
    url: null,
    license: "",
    reason: "Липсва съгласие на говорителя.",
    limit: 0,
    preview: null,
  },
];
test.beforeEach(async ({ page }) => {
  await page.route("**/api/state", (route) =>
    route.fulfill({
      json: {
        voices: [
          { id: "story_bg", name: "Разказвач" },
          { id: "elf_bg", name: "Елф" },
        ],
        jobs: [],
        datasets: [],
        prompts: [],
        recordings: [],
        ratings: [],
        versions: [
          { voice_id: "elf_bg", revision: "elf_bg-v1" },
          { voice_id: "elf_bg", revision: "elf_bg-v2" },
        ],
      },
    }),
  );
  await page.route("**/api/library", (route) =>
    route.fulfill({ json: { items, busy: false } }),
  );
  await page.route("**/api/library/start", (route) =>
    route.fulfill({ json: {} }),
  );
});
test("library fixture shows licensing, excludes waiting voices and queues only available sources", async ({
  page,
}, info) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/#library");
  await expect(page.getByText("Липсва съгласие на говорителя.")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Глас за преглед" }).getByRole("button"),
  ).toHaveCount(0);
  await expect(page.getByLabel("Проба на Елф")).toHaveAttribute(
    "src",
    "/api/library/elf/sample",
  );
  await page.screenshot({
    path: info.outputPath("library-desktop.png"),
    fullPage: true,
  });
  const started = page.waitForRequest((r) =>
    r.url().endsWith("/api/library/start"),
  );
  await page.getByText("Обучи всички налични (1)").click();
  expect((await started).postDataJSON()).toEqual({ ids: ["santa"] });
  await expect(page.getByRole("status")).toHaveText(
    "Заявката за обучение е приета.",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(390);
  await page.screenshot({
    path: info.outputPath("library-mobile.png"),
    fullPage: true,
  });
  await page.getByRole("searchbox").fill("коледа");
  await expect(page.locator(".dataset-card")).toHaveCount(1);
});
test("library fixture deep links select the requested speaker and exact candidate", async ({
  page,
}) => {
  await page.goto("/#library");
  await page
    .getByRole("region", { name: "Елф" })
    .getByRole("link", { name: "Сравни" })
    .click();
  await expect(page.getByLabel("Избери глас")).toHaveValue("elf_bg");
  await expect(
    page.getByRole("combobox", { name: "Модел", exact: true }),
  ).toHaveValue("elf_bg-v2");
  await expect(page.locator("select[name=revision]")).toHaveValue("elf_bg-v2");
  await page.getByRole("link", { name: "Библиотека с данни" }).click();
  await page
    .getByRole("region", { name: "Разказвач" })
    .getByRole("link", { name: "Сесии" })
    .click();
  await expect(page.getByLabel("Избери глас")).toHaveValue("story_bg");
  await expect(
    page.getByRole("heading", { name: "Нова сесия за „Разказвач“" }),
  ).toBeVisible();
});
test("busy library fixture locks starts and keeps navigation available", async ({
  page,
}) => {
  await page.route("**/api/library", (route) =>
    route.fulfill({ json: { items, busy: true } }),
  );
  await page.goto("/#library");
  await expect(
    page.getByRole("button", { name: "Подготовка…" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Започни обучение" }),
  ).toBeDisabled();
  await expect(page.getByRole("link", { name: "Сравни" })).toBeVisible();
});
