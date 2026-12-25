import { describe, it, expect } from "vitest";
import { time, nextPrompt, upload } from "./api";
import { micFailure } from "./capture";
describe("studio session", () => {
  const prompts = ["a", "b", "c"].map((id) => ({
    id,
    display_text: id,
    spoken_text: id,
    split: "train" as const,
  }));
  it("advances to the next unaccepted prompt and wraps", () => {
    expect(nextPrompt(prompts, new Set(["b"]), "a")).toBe("c");
    expect(nextPrompt(prompts, new Set(["a"]), "c")).toBe("b");
    expect(nextPrompt(prompts, new Set(["a", "b", "c"]), "c")).toBeUndefined();
  });
  it("counts accepted minutes beyond an hour", () => {
    expect(time(3700.9)).toBe("61:40");
  });
  it("preserves actual media type", () => {
    const form = upload(
      "test",
      "a",
      " hello ",
      new File(["test"], "take.webm", { type: "audio/webm" }),
    );
    expect((form.get("file") as File).type).toBe("audio/webm");
    expect(form.get("spoken_text")).toBe("hello");
  });
  it("distinguishes permission and missing hardware", () => {
    expect(micFailure({ name: "NotAllowedError" })).toContain("Разреши");
    expect(micFailure({ name: "NotFoundError" })).toContain("Свържи");
  });
});
