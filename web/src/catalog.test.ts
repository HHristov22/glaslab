import { describe, it, expect } from "vitest";
import {
  group,
  eligibleIds,
  matching,
  statusLabels,
  type SourceItem,
  type SourceStatus,
} from "./catalog";

function source(id: string, name: string, status: SourceStatus): SourceItem {
  return {
    id,
    name,
    status,
    source: "Димитър · CC0",
    description: "",
    license: "CC0",
    url: null,
    reason: null,
    accepted: 0,
    limit: 8,
    seconds: 0,
    job_id: null,
    voice_id: null,
    step: null,
    revision: null,
    preview: null,
  };
}
describe("library selection", () => {
  const items = [
    source("santa", "Дядо Коледа", "available"),
    source("elf", "Елф", "completed"),
    source("blocked", "Проба", "waiting"),
  ];
  it("queues only available items, leaving existing training and unresolved rights untouched", () => {
    const all = (Object.keys(statusLabels) as SourceStatus[]).map((status) =>
      source(status, "", status),
    );
    expect(eligibleIds(all)).toEqual(["available"]);
  });
  it("matches Cyrillic text, source and status together", () => {
    expect(matching(items, "completed", " ДИМИТЪР ")).toEqual([items[1]]);
    expect(matching(items, "all", "коледа")).toEqual([items[0]]);
    expect(matching(items, "blocked", "елф")).toEqual([]);
  });
  it("distinguishes paused work and unfinished imports from completed training", () => {
    expect(
      ["queued", "importing", "running", "stopping"].map((x) =>
        group(x as SourceStatus),
      ),
    ).toEqual(Array(4).fill("active"));
    expect(
      ["waiting", "failed", "stopped"].map((x) => group(x as SourceStatus)),
    ).toEqual(Array(3).fill("blocked"));
  });
});
