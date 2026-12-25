import type { Job } from "./api";

export type SourceStatus =
  Job["status"] | "available" | "waiting" | "importing";
export type SourceItem = {
  id: string;
  name: string;
  description: string;
  source: string;
  url: string | null;
  license: string;
  status: SourceStatus;
  reason: string | null;
  voice_id: string | null;
  accepted: number;
  seconds: number;
  limit: number;
  job_id: string | null;
  step: number | null;
  revision: string | null;
  preview: string | null;
  styled?: string | null;
};
export type Catalog = { items: SourceItem[]; busy: boolean };

export const statusLabels: Record<SourceStatus, string> = {
  available: "За обучение",
  waiting: "Изчаква",
  importing: "Импорт",
  queued: "На опашка",
  running: "Обучава се",
  stopping: "Спиране…",
  stopped: "Спряно",
  failed: "Грешка",
  completed: "Обучен модел",
};
export const filters = {
  all: "Всички",
  available: "За обучение",
  active: "В процес",
  completed: "Обучени",
  blocked: "За преглед",
};
export type Filter = keyof typeof filters;
export function group(status: SourceStatus): Exclude<Filter, "all"> {
  switch (status) {
    case "available":
    case "completed":
      return status;
    case "waiting":
    case "stopped":
    case "failed":
      return "blocked";
    default:
      return "active";
  }
}
export function eligibleIds(items: SourceItem[]) {
  return items
    .filter((item) => item.status === "available")
    .map((item) => item.id);
}
export function matching(items: SourceItem[], filter: Filter, query: string) {
  const search = query.trim().toLocaleLowerCase("bg");
  return items.filter(
    (item) =>
      (filter === "all" || group(item.status) === filter) &&
      [item.name, item.description, item.source, item.license, item.voice_id]
        .join(" ")
        .toLocaleLowerCase("bg")
        .includes(search),
  );
}
