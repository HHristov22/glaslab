import { test, expect } from "@playwright/test";

test("live library matches the local catalog and plays a real candidate when present", async ({
  page,
  request,
}, info) => {
  const response = await request.get("/api/library");
  expect(response.ok()).toBeTruthy();
  const { items } = await response.json();
  await page.goto("/#library");
  await expect(page.locator(".dataset-card")).toHaveCount(items.length);
  for (const item of items) {
    const card = page.getByRole("region", { name: item.name, exact: true });
    await expect(card).toBeVisible();
    if (item.status === "waiting")
      await expect(card.getByRole("button")).toHaveCount(0);
  }
  await page.screenshot({
    path: info.outputPath("library-live.png"),
    fullPage: true,
  });
  for (const item of items) {
    if (!item.preview) continue;
    const card = page.getByRole("region", { name: item.name, exact: true });
    const seconds = await card
      .locator("audio")
      .evaluate(async (el: HTMLAudioElement) => {
        el.muted = true;
        await el.play();
        el.pause();
        return el.duration;
      });
    expect(seconds).toBeGreaterThan(0.1);
    await card.getByRole("link", { name: "Сравни" }).click();
    await expect(page.getByLabel("Избери глас")).toHaveValue(item.voice_id);
    await expect(page.locator("select[name=revision]")).toHaveValue(
      item.revision,
    );
    await page.getByRole("link", { name: "Библиотека с данни" }).click();
  }
});
