import { test, expect } from "@playwright/test";
test.beforeEach(async ({ request, page }) => {
  const voice = "fixture_" + Date.now();
  const created = await request.post("/api/voices", {
    data: { name: "Тест", id: voice, origin: "QA only" },
  });
  expect(created.ok()).toBe(true);
  await page.addInitScript((id) => {
    window.localStorage.setItem("voice", id);
    window.sessionStorage.setItem("fixture", id);
  }, voice);
});
test.afterEach(async ({ request, page }) => {
  const voice = await page.evaluate(() =>
    window.sessionStorage.getItem("fixture"),
  );
  if (voice && /^fixture_\d+$/.test(voice))
    expect((await request.delete("/api/voices/" + voice)).ok()).toBe(true);
});

test("desktop and mobile fit, isolated evaluation queue and restored position", async ({
  page,
}, info) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#studio");
  await expect(page.locator(".script")).toContainText("Добро утро");
  await expect(page.locator(".scroll button")).toHaveCount(100);
  expect(await page.evaluate(() => document.body.scrollHeight)).toBeLessThan(
    1100,
  );
  await page.screenshot({
    path: info.outputPath("desktop.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Пропусни" }).click();
  await page.reload();
  await expect(page.locator(".script")).toContainText("Щъркелът");
  await page.getByLabel("Набор реплики").selectOption("validation");
  await expect(page.locator(".scroll button")).toHaveCount(10);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(390);
  await page.screenshot({
    path: info.outputPath("mobile.png"),
    fullPage: true,
  });
});
test("browser denies recording without sending audio", async ({ page }) => {
  await page.context().grantPermissions([]);
  await page.goto("/");
  await page.getByRole("button", { name: /Запиши/ }).click();
  await expect(page.getByRole("alert")).toContainText("няма достъп");
});
test("virtual microphone uploads real browser media to a temporary speaker and rejects corrupt imports", async ({
  page,
  request,
  context,
}) => {
  const voice = "qa_" + Date.now();
  const created = await request.post("/api/voices", {
    data: {
      name: "Тестова среда",
      id: voice,
      origin: "Chromium fake microphone, QA only",
    },
  });
  expect(created.ok()).toBe(true);
  try {
    await context.grantPermissions(["microphone"]);
    await page.goto("/#studio");
    await page.getByLabel("Избери глас").selectOption(voice);
    await expect(page.locator(".switch strong")).toHaveText("Тестова среда");
    await page.getByRole("button", { name: /Запиши/ }).click();
    await expect(page.locator(".levels")).toBeVisible();
    await expect(page.locator(".timer")).toContainText("00:02");
    await page.getByRole("button", { name: /Спри/ }).click();
    await expect(page.getByRole("button", { name: "Приеми" })).toBeVisible();
    await page.getByRole("button", { name: "Чуй" }).click();
    await expect(page.getByRole("button", { name: "Пауза" })).toBeVisible();
    const pending = page.waitForResponse((r) =>
      r.url().endsWith("/api/recordings"),
    );
    await page.getByRole("button", { name: "Приеми" }).click();
    const result = await pending;
    expect(result.ok()).toBe(true);
    const take = await result.json();
    expect(take.voice_id).toBe(voice);
    expect(take.format).toBe("matroska");
    expect(take.duration).toBeGreaterThan(1);
    const wav = await request.get("/api/recordings/" + take.id + "/audio");
    expect((await wav.body()).subarray(0, 4).toString()).toBe("RIFF");
    await page.getByRole("button", { name: /Импорт/ }).click();
    await page
      .locator('input[accept=".wav"]')
      .setInputFiles({
        name: "broken.wav",
        mimeType: "audio/wav",
        buffer: Buffer.from("RIFFabc"),
      });
    await page.getByRole("button", { name: "Импортирай" }).click();
    await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
      "Повреден",
    );
    await page.getByLabel("Затвори", { exact: true }).click();
    await page.getByLabel("Добави реплика").click();
    await page
      .getByLabel("Текст на репликата")
      .fill("Това е проверка на допълнителните реплики.");
    await page.getByRole("button", { name: "Добави", exact: true }).click();
    await expect(page.locator(".script")).toContainText("допълнителните");
    await page
      .getByLabel("Избери глас")
      .selectOption(
        await page.evaluate(() => sessionStorage.getItem("fixture")!),
      );
    await expect(page.locator(".scroll button")).toHaveCount(100);
  } finally {
    expect((await request.delete("/api/voices/" + voice)).ok()).toBe(true);
  }
});
test("baseline preview is playable and navigable", async ({ page }) => {
  await page.goto("/#compare");
  await page.getByRole("button", { name: "Създай проба" }).click();
  await expect(page.locator("audio")).toBeVisible();
  expect(
    await page.locator("audio").evaluate(async (el: HTMLAudioElement) => {
      await el.play();
      return el.duration;
    }),
  ).toBeGreaterThan(0.1);
  for (const name of ["Гласове", "Записи", "Обучение", "Публикуване"]) {
    await page.getByRole("link", { name, exact: true }).click();
    await expect(page.locator("h1")).toHaveText(name);
  }
});
