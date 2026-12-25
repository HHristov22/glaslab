import { useMutation, useQueryClient } from "@tanstack/react-query";

export type Voice = {
  avatar?: string;
  id: string;
  name: string;
  language: string;
  description: string;
  origin: string;
  active: string | null;
};
export type Prompt = {
  voice_id?: string;
  id: string;
  split: "train" | "validation" | "test";
  display_text: string;
  spoken_text: string;
};
export type Recording = {
  id: string;
  voice_id: string;
  prompt_id: string;
  spoken_text: string;
  normalized: string;
  duration: number;
  issues: string[];
  accepted: boolean;
};
export type Job = {
  id: string;
  voice_id: string;
  dataset_id: string;
  device: string;
  epochs: number;
  batch_size: number;
  base: string;
  status:
    "queued" | "running" | "stopping" | "stopped" | "failed" | "completed";
  progress: {
    step?: number;
    epoch?: number;
    loss?: number;
    loss_d?: number;
    mel?: number;
    checkpoint_step?: number;
    max_rss_bytes?: number;
    mps_driver_bytes?: number;
    cuda_peak_bytes?: number;
    seconds?: number;
    checkpoint?: string;
    error?: string;
  };
};
export type State = {
  ratings: {
    revision: string;
    prompt_id: string;
    naturalness: number;
    similarity: number;
    stress: number;
    clarity: number;
  }[];
  ready: boolean;
  voices: Voice[];
  prompts: Prompt[];
  recordings: Recording[];
  datasets: { id: string; voice_id: string; count: number }[];
  jobs: Job[];
  versions: { voice_id: string; revision: string; approved: boolean }[];
};
export type ScreenProps = { data: State; voice: Voice };
export async function request(
  path: string,
  payload?: object,
  method = payload ? "POST" : "GET",
) {
  const form = payload instanceof FormData;
  const response = await fetch("/api" + path, {
    method,
    headers: payload && !form ? { "Content-Type": "application/json" } : {},
    body: form ? payload : JSON.stringify(payload),
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({})))?.detail;
    throw new Error(
      typeof detail === "string"
        ? detail
        : response.status === 422
          ? "Провери полетата във формуляра."
          : "Сървърът не изпълни заявката. Опитай отново.",
    );
  }
  return response;
}
export function useAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ([path, payload = {}, method = "POST"]: [
      string,
      object?,
      string?,
    ]) => {
      const response = await request(
        path,
        method === "DELETE" ? undefined : payload,
        method,
      );
      return response.status === 204 ? null : response.json();
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["state"] }),
  });
}
export function upload(
  voice: string,
  prompt: string,
  text: string,
  file: File,
) {
  const payload = new FormData();
  payload.append("voice_id", voice);
  payload.append("prompt_id", prompt);
  payload.append("spoken_text", text.trim());
  payload.append("file", file);
  return payload;
}
export function time(seconds: number) {
  const pad = (n: number) => String(Math.floor(n)).padStart(2, "0");
  return pad(seconds / 60) + ":" + pad(seconds % 60);
}
export function nextPrompt(
  prompts: Prompt[],
  accepted: Set<string>,
  current: string,
) {
  const i = prompts.findIndex((p) => p.id === current);
  return [...prompts.slice(i + 1), ...prompts.slice(0, i + 1)].find(
    (p) => !accepted.has(p.id),
  )?.id;
}
