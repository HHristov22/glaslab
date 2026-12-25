import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Check, Play, Square, Download, Shuffle } from "lucide-react";
import { type ScreenProps, type Job, request, time, useAction } from "./api";

const labels = {
  queued: "На опашка",
  running: "В ход",
  stopping: "Спиране…",
  stopped: "Спряно",
  failed: "Прекъснато",
  completed: "Завършено",
};
function Run({ job: j }: { job: Job }) {
  const action = useAction();
  const p = j.progress;
  return (
    <section className="stack">
      <div className="row justify-between flex-wrap">
        <h2>{labels[j.status]}</h2>
        <span>
          {j.base} · {j.device.toUpperCase()} · Партида {j.batch_size}
        </span>
      </div>
      <small>Папка · private/runs/{j.id}</small>
      <p>
        Епоха {p.epoch ?? "—"} от {j.epochs} · Стъпка {p.step ?? "—"} · Загуба{" "}
        {p.loss?.toLocaleString("bg") ?? "—"} · Време{" "}
        {p.seconds == null ? "—" : time(p.seconds)}
      </p>
      {p.loss_d != null && (
        <p>
          Загуба на дискриминатора · {p.loss_d.toFixed(3)} · Мел-спектър ·{" "}
          {p.mel?.toFixed(3)}
        </p>
      )}
      {p.max_rss_bytes != null && (
        <small>
          Пик на паметта на процеса · {(p.max_rss_bytes / 1e9).toFixed(2)} GB
          {p.mps_driver_bytes != null &&
            " · MPS драйвер · " + (p.mps_driver_bytes / 1e9).toFixed(2) + " GB"}
          {p.cuda_peak_bytes != null &&
            " · Пик на CUDA · " + (p.cuda_peak_bytes / 1e9).toFixed(2) + " GB"}
        </small>
      )}
      <p>
        Последна контролна точка · {p.checkpoint || "Няма"}{" "}
        {p.checkpoint_step ? "· стъпка " + p.checkpoint_step : ""}
      </p>
      {p.error && <p role="alert">{p.error}</p>}
      {action.error && <p role="alert">{action.error.message}</p>}
      {["queued", "running"].includes(j.status) && (
        <button
          disabled={action.isPending}
          onClick={() => action.mutate(["/jobs/" + j.id + "/stop"])}
        >
          <Square />
          Спри безопасно
        </button>
      )}
      {["stopped", "failed"].includes(j.status) && (
        <button
          disabled={action.isPending}
          onClick={() => action.mutate(["/jobs/" + j.id + "/resume"])}
        >
          <Play />
          Възобнови
        </button>
      )}
      {j.status === "completed" && (
        <a href="#compare" className="button">
          Сравни моделите
        </a>
      )}
    </section>
  );
}

export function Training({ data, voice }: ScreenProps) {
  const datasets = data.datasets
    .filter((d) => d.voice_id === voice.id)
    .reverse();
  const jobs = data.jobs.filter((j) => j.voice_id === voice.id).reverse();
  const save = useAction();
  return (
    <div className="stack">
      <section className="stack">
        <h2>Нова сесия за „{voice.name}“</h2>
        {!datasets.length && (
          <p>
            Първо създай версия на корпуса от{" "}
            <a className="underline" href="#recordings">
              приетите записи
            </a>
            .
          </p>
        )}
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            save.mutate([
              "/jobs",
              {
                voice_id: voice.id,
                dataset_id: form.get("dataset_id"),
                output_name: form.get("output_name"),
                base: form.get("base"),
                device: form.get("device"),
                epochs: Number(form.get("epochs")),
                batch_size: Number(form.get("batch_size")),
              },
            ]);
          }}
        >
          <div className="grid2">
            <label>
              Корпус
              <select name="dataset_id" required>
                {datasets.length ? (
                  datasets.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.id.slice(0, 10)} · {d.count} реплики
                    </option>
                  ))
                ) : (
                  <option value="">Няма запазена версия</option>
                )}
              </select>
            </label>
            <label>
              Начален модел
              <select name="base">
                <option value="dimitar">Димитър · дообучаване</option>
                <option value="scratch">От нулата</option>
              </select>
            </label>
            <label>
              Устройство
              <select name="device">
                <option value="cpu">CPU</option>
                <option value="mps">MPS · експериментално</option>
                <option value="cuda">CUDA · изисква NVIDIA</option>
              </select>
            </label>
            <label>
              Епохи
              <input
                name="epochs"
                type="number"
                min={1}
                max={5000}
                defaultValue={1}
                required
              />
            </label>
            <label>
              Размер на партидата
              <input
                name="batch_size"
                type="number"
                min={1}
                max={32}
                defaultValue={1}
                required
              />
            </label>
            <label>
              Изходна папка в private/runs
              <input
                name="output_name"
                maxLength={32}
                pattern="[a-z0-9_]*"
                placeholder="Например test_01"
                title="Малки латински букви, цифри и долна черта"
              />
            </label>
          </div>
          <small>
            Към името се добавя уникален номер. Всяка сесия получава отделна
            папка в private/runs. Една епоха служи за проверка на процеса.
          </small>
          <button
            className="primary"
            disabled={!datasets.length || save.isPending}
          >
            <Play />
            Започни обучение
          </button>
          {save.error && <p role="alert">{save.error.message}</p>}
        </form>
      </section>
      {datasets.length > 0 && (
        <section className="stack">
          <h2>Частни архиви</h2>
          {datasets.map((d) => (
            <div key={d.id} className="row justify-between flex-wrap">
              <code>
                {d.id.slice(0, 10)} · {d.count} реплики
              </code>
              <a
                className="button"
                download
                href={"/api/datasets/" + d.id + "/download"}
              >
                <Download />
                Изтегли корпуса
              </a>
            </div>
          ))}
        </section>
      )}
      {jobs.map((j) => (
        <Run key={j.id} job={j} />
      ))}
    </div>
  );
}

async function sound(path: string, body: object) {
  const response = await request(path, body);
  return {
    blob: await response.blob(),
    ms: response.headers.get("X-Latency-Ms"),
    rtf: response.headers.get("X-RTF"),
  };
}
function Player({ blob, heard }: { blob: Blob; heard?: () => void }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const u = URL.createObjectURL(blob);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [blob]);
  return <audio controls src={url || undefined} onEnded={heard} />;
}
function Preview({ revisions }: { revisions: string[] }) {
  const [revision, setRevision] = useState(revisions[0]);
  const [effect, setEffect] = useState(false);
  const character = /^(santa|elf|orion|spark)_bg-/.test(revision);
  const [text, setText] = useState("Днес те чака чудесна изненада!");
  const audio = useMutation({
    mutationFn: () =>
      sound("/preview", { revision, text, effect: character && effect }),
  });
  return (
    <section className="stack">
      <h2>Проба с нов текст</h2>
      <label>
        Модел
        <select
          disabled={audio.isPending}
          value={revision}
          onChange={(e) => {
            setRevision(e.target.value);
            setEffect(false);
            audio.reset();
          }}
        >
          {revisions.map((v) => (
            <option key={v} value={v}>
              {v === "dimitar" ? "Димитър · външен модел" : v}
            </option>
          ))}
        </select>
      </label>
      <label>
        Текст до 400 знака
        <textarea
          disabled={audio.isPending}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            audio.reset();
          }}
          maxLength={400}
        />
      </label>
      {character && (
        <label className="row">
          <input
            type="checkbox"
            checked={effect}
            disabled={audio.isPending}
            onChange={(e) => {
              setEffect(e.target.checked);
              audio.reset();
            }}
          />
          Ефект за персонажа · само за прослушване, извън ONNX
        </label>
      )}
      <button
        disabled={audio.isPending || !text.trim()}
        onClick={() => audio.mutate()}
        className="primary"
      >
        {audio.isPending ? "Синтезиране…" : "Създай проба"}
      </button>
      {audio.error && <p role="alert">{audio.error.message}</p>}
      {audio.data && <Player blob={audio.data.blob} />}
    </section>
  );
}
const axes = {
  naturalness: "Естественост",
  similarity: "Прилика",
  stress: "Ударения",
  clarity: "Разбираемост",
};
function Trial({
  revision,
  prompt,
  letter,
  revealed,
}: {
  revision: string;
  prompt: string;
  letter: string;
  revealed: boolean;
}) {
  const [heard, setHeard] = useState(false);
  const rate = useAction();
  const [audio] = useState(() => ({ revision, prompt_id: prompt }));
  const synth = useMutation({ mutationFn: () => sound("/compare", audio) });
  const sample = synth.data;
  return (
    <section className="stack">
      <h2>Проба {letter}</h2>
      {!sample && (
        <button disabled={synth.isPending} onClick={() => synth.mutate()}>
          {synth.isPending ? "Синтезиране…" : "Подготви звука"}
        </button>
      )}
      {synth.error && <p role="alert">{synth.error.message}</p>}
      {sample && (
        <>
          <Player blob={sample.blob} heard={() => setHeard(true)} />
          <small>
            Латентност {sample.ms} ms · RTF {sample.rtf}
          </small>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const values = Object.fromEntries(
                Array.from(
                  new FormData(e.currentTarget).entries(),
                  ([k, v]) => [k, Number(v)],
                ),
              );
              rate.mutate(["/ratings", { ...audio, ...values }]);
            }}
          >
            {Object.entries(axes).map(([key, title]) => (
              <label key={key} className="row justify-between">
                {title}
                <select
                  style={{ width: 95, margin: 0 }}
                  required
                  defaultValue=""
                  name={key}
                >
                  <option value="">1 – 5</option>
                  {[1, 2, 3, 4, 5].map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
            ))}
            <button disabled={!heard || rate.isPending || rate.isSuccess}>
              {rate.isSuccess
                ? "Оценките са запазени"
                : heard
                  ? "Запази оценките"
                  : "Изслушай до края"}
            </button>
            {rate.error && <p role="alert">{rate.error.message}</p>}
          </form>
        </>
      )}
      {revealed && <p>{revision === "dimitar" ? "Димитър" : revision}</p>}
    </section>
  );
}
export function Compare({
  data,
  voice,
  preferredRevision,
}: ScreenProps & { preferredRevision?: string }) {
  const prompts = data.prompts.filter((p) => p.split !== "train");
  const revisions = data.versions
    .filter((v) => v.voice_id === voice.id)
    .map((v) => v.revision);
  const initial =
    preferredRevision && revisions.includes(preferredRevision)
      ? preferredRevision
      : undefined;
  const [pair, setPair] = useState<{
    models: string[];
    prompt: string;
    id: number;
  }>();
  const [revealed, reveal] = useState(false);
  return (
    <div className="stack">
      <Preview
        key={initial || "dimitar"}
        revisions={
          initial
            ? [initial, "dimitar", ...revisions.filter((r) => r !== initial)]
            : ["dimitar", ...revisions]
        }
      />
      <section className="stack">
        <h2>Сляпо сравнение A/B</h2>
        {!revisions.length ? (
          <p>
            След обучението тук ще можеш да сравниш „{voice.name}“ с Димитър.
          </p>
        ) : (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const models = ["dimitar", String(f.get("revision"))];
              setPair({
                models: Math.random() < 0.5 ? models.reverse() : models,
                prompt: String(f.get("prompt")),
                id: Date.now(),
              });
              reveal(false);
            }}
          >
            <label>
              Кандидат срещу Димитър
              <select name="revision" key={initial} defaultValue={initial}>
                {revisions.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
            <label>
              Оценъчна реплика
              <select name="prompt">
                {prompts.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.display_text}
                  </option>
                ))}
              </select>
            </label>
            <button>
              <Shuffle />
              Разбъркай пробите
            </button>
          </form>
        )}
      </section>
      {pair && (
        <>
          <p>{prompts.find((p) => p.id === pair.prompt)?.spoken_text}</p>
          <div className="grid2">
            {pair.models.map((revision, i) => (
              <Trial
                key={pair.id + revision}
                revision={revision}
                prompt={pair.prompt}
                letter={i ? "B" : "A"}
                revealed={revealed}
              />
            ))}
          </div>
          <button onClick={() => reveal(true)} disabled={revealed}>
            Покажи моделите
          </button>
        </>
      )}
      {(!pair || revealed) &&
        ["dimitar", ...revisions].map((v) => {
          const ratings = data.ratings.filter((r) => r.revision === v);
          if (!ratings.length) return null;
          return (
            <section key={v} className="stack">
              <h2>Средни оценки · {v === "dimitar" ? "Димитър" : v}</h2>
              <small>Брой оценки — {ratings.length}</small>
              {(Object.keys(axes) as Array<keyof typeof axes>).map((k) => (
                <div key={k} className="row justify-between">
                  {axes[k]}
                  <strong>
                    {(
                      ratings.reduce((sum, r) => sum + r[k], 0) / ratings.length
                    ).toLocaleString("bg", { maximumFractionDigits: 2 })}{" "}
                    / 5
                  </strong>
                </div>
              ))}
            </section>
          );
        })}
    </div>
  );
}

export function Publish({ data, voice }: ScreenProps) {
  const versions = data.versions
    .filter((v) => v.voice_id === voice.id)
    .reverse();
  const action = useAction();
  return (
    <div className="stack">
      <section className="stack">
        <h2>{voice.name} · Локален API</h2>
        <p>
          {voice.active
            ? "Активна версия " + voice.active
            : "Няма активна версия."}
        </p>
        <p>
          Преди одобрение прослушай гласа в{" "}
          <a href="#compare" className="underline">
            „Сравнение“
          </a>
          . За връщане към предишна версия я активирай от списъка.
        </p>
        {voice.active && (
          <button
            disabled={action.isPending}
            onClick={() =>
              action.mutate(["/voices/" + voice.id + "/deactivate"])
            }
          >
            Деактивирай гласа
          </button>
        )}
        {action.error && <p role="alert">{action.error.message}</p>}
      </section>
      {versions.map((v) => (
        <section className="stack" key={v.revision}>
          <p>
            {v.revision} · {v.approved ? "Одобрена" : "За прослушване"}
          </p>
          <div className="row flex-wrap">
            <a
              className="button"
              href={"/api/versions/" + v.revision + "/download"}
              download
            >
              <Download />
              Изтегли ONNX
            </a>
            {!v.approved ? (
              <button
                className="primary"
                disabled={action.isPending}
                onClick={() =>
                  confirm(
                    "Прослуша ли " +
                      v.revision +
                      "? Одобрението ще позволи активирането на тази версия.",
                  ) && action.mutate(["/versions/" + v.revision + "/approve"])
                }
              >
                <Check />
                Одобри версията
              </button>
            ) : (
              voice.active !== v.revision && (
                <button
                  className="primary"
                  disabled={action.isPending}
                  onClick={() =>
                    action.mutate(["/versions/" + v.revision + "/activate"])
                  }
                >
                  Активирай
                </button>
              )
            )}
          </div>
        </section>
      ))}
    </div>
  );
}
