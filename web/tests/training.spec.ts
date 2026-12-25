import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";

if (process.env.GLASLAB_TRAINING_TEST === "1") {
  test("real CC0 WAV import, CPU training, comparison and release gate", async ({
    page,
    request,
  }) => {
    test.setTimeout(120000);
    const voice = "probe_" + randomUUID().replaceAll("-", "");
    const dir = mkdtempSync(resolve("../private", "browser-probe-"));
    try {
      const phrase = execFileSync(
        resolve("../.venv/bin/python"),
        [
          "-c",
          "from pathlib import Path; import sys,technical_probe as p; p.dataset(Path(sys.argv[1])); print(p.TRANSCRIPT)",
          dir,
        ],
        { cwd: resolve("../ml"), encoding: "utf8" },
      ).trim();
      const created = await request.post("/api/voices", {
        data: {
          id: voice,
          name: "Димитър QA",
          origin: "OHF-Voice Dimitar CC0 0000000001.mp3",
        },
      });
      expect(created.ok()).toBe(true);
      try {
        const prompt = await request.post("/api/prompts", {
          data: { voice_id: voice, display_text: phrase, spoken_text: phrase },
        });
        expect(prompt.ok()).toBe(true);
        const id = (await prompt.json()).id;
        await page.goto("/#recordings");
        await page.getByLabel("Избери глас").selectOption(voice);
        await expect(page.locator(".switch strong")).toHaveText("Димитър QA");
        await page.getByRole("button", { name: /Импорт/ }).click();
        await page
          .locator('input[accept=".wav"]')
          .setInputFiles(resolve(dir, "wav/1.wav"));
        await page.getByRole("dialog").locator("select").selectOption(id);
        await page.getByRole("button", { name: "Импортирай" }).click();
        await expect(page.getByRole("dialog")).toContainText(
          "Запазени записи — 1",
        );
        await page.getByLabel("Затвори", { exact: true }).click();
        await page
          .getByRole("button", { name: "Създай версия на корпуса" })
          .click();
        await page.getByText("Към обучение").click();
        await page.locator('[name="output_name"]').fill("browser");
        await page.getByRole("button", { name: "Започни обучение" }).click();
        await expect(page.getByText("Сравни моделите")).toBeVisible({
          timeout: 90000,
        });
        await page.getByText("Сравни моделите").click();
        await page.getByText("Разбъркай пробите").click();
        for (let i = 0; i < 2; i++)
          await page.getByText("Подготви звука").first().click();
        await expect(page.locator("audio")).toHaveCount(2);
        await page.getByRole("link", { name: "Публикуване" }).click();
        await expect(page.getByText("Изтегли ONNX")).toBeVisible();
        await expect(page.getByText("Одобри версията")).toBeVisible();
        await expect(page.getByText("Няма активна версия.")).toBeVisible();
      } finally {
        expect((await request.delete("/api/voices/" + voice)).ok()).toBe(true);
      }
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
}
