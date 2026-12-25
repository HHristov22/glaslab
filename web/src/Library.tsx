import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Mic, Pencil, Trash2, Database, Headphones } from "lucide-react";
import Papa from "papaparse";
import { useQueryClient } from "@tanstack/react-query";
import {
  type ScreenProps,
  type Voice,
  type Recording,
  request,
  upload,
  useAction,
} from "./api";

const schema = z.object({
  name: z.string().trim().min(1, "Въведи име.").max(70, "Името е до 70 знака."),
  id: z
    .string()
    .regex(
      /^[a-z][a-z0-9_]{1,39}$/,
      "Въведи 2–40 малки латински букви, цифри или долна черта. Започни с буква.",
    ),
  avatar: z.string().max(12, "Избери инициали или едно емоджи."),
  description: z.string().trim().max(400, "Съкрати описанието до 400 знака."),
  origin: z
    .string()
    .trim()
    .min(3, "Посочи чий е гласът и с какво разрешение го използваш.")
    .max(400, "Съкрати до 400 знака."),
});
function Editor({
  voice,
  close,
  choose,
}: {
  voice?: Voice;
  close: () => void;
  choose: (id: string) => void;
}) {
  const save = useAction();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { ...voice, avatar: voice?.avatar || "" },
  });
  return (
    <section>
      <h2 className="mb-4">{voice ? "Редактирай гласа" : "Добави глас"}</h2>
      <form
        className="stack"
        onSubmit={handleSubmit(({ id, ...fields }) => {
          const body = { language: "bg", ...fields };
          save.mutate(
            voice
              ? ["/voices/" + id, body, "PATCH"]
              : ["/voices", { id, ...body }],
            {
              onSuccess: () => {
                close();
                choose(id);
              },
            },
          );
        })}
      >
        <div className="grid2">
          <label>
            Име
            <input {...register("name")} placeholder="Христо" />
          </label>
          <label>
            Постоянен идентификатор
            <input
              {...register("id")}
              readOnly={!!voice}
              placeholder="hristo_bg"
            />
          </label>
          <label>
            Език
            <select>
              <option>Български</option>
            </select>
          </label>
          <label>
            Аватар (инициали или емоджи)
            <input {...register("avatar")} maxLength={12} />
          </label>
          <label>
            Описание
            <textarea {...register("description")} />
          </label>
          <label>
            Произход и разрешение за обучение
            <textarea
              {...register("origin")}
              placeholder="Моят глас за обучение и синтез в GlasLab"
            />
          </label>
        </div>
        {Object.values(errors).map((e) => (
          <p role="alert" key={e.message}>
            {e.message}
          </p>
        ))}
        {save.error && <p role="alert">{save.error.message}</p>}
        <div className="row">
          <button disabled={save.isPending} className="primary">
            Запази
          </button>
          <button type="button" onClick={close}>
            Отказ
          </button>
        </div>
      </form>
    </section>
  );
}
export function Voices({
  data,
  voice,
  choose,
  create,
  close,
}: ScreenProps & {
  choose: (id: string) => void;
  create: boolean;
  close: () => void;
}) {
  const [edit, setEdit] = useState<Voice>();
  const remove = useAction();
  return (
    <div className="stack">
      {(create || edit || !voice) && (
        <Editor
          key={create ? "new" : edit?.id}
          voice={create ? undefined : edit}
          choose={choose}
          close={() => {
            close();
            setEdit(undefined);
          }}
        />
      )}
      {remove.error && <p role="alert">{remove.error.message}</p>}
      <div className="grid2">
        {data.voices.map((v) => (
          <section key={v.id} className="stack">
            <div className="row">
              <span className="avatar">{v.avatar || v.name[0]}</span>
              <div className="min-w-0">
                <h2 className="break-all">{v.name}</h2>
                <small>{v.id} · Български</small>
              </div>
              <button
                className="icon ml-auto"
                aria-label={"Редактирай " + v.name}
                onClick={() => {
                  close();
                  setEdit(v);
                  window.scrollTo(0, 0);
                }}
              >
                <Pencil />
              </button>
              <button
                className="icon danger"
                disabled={remove.isPending}
                aria-label={"Изтрий " + v.name}
                onClick={() => {
                  if (
                    confirm(
                      "Да изтрия ли гласа „" +
                        v.name +
                        "“ с всички записи, модели и версии? Това действие не може да се отмени.",
                    )
                  )
                    remove.mutate(["/voices/" + v.id, {}, "DELETE"], {
                      onSuccess: () => setEdit(undefined),
                    });
                }}
              >
                <Trash2 />
              </button>
            </div>
            <p>{v.description || "Без описание"}</p>
            <small>{v.origin}</small>
            <p>
              {v.active
                ? "Активна версия " + v.active
                : data.versions.some((r) => r.voice_id === v.id)
                  ? "Има обучен модел без активна версия"
                  : "Чернова · Без обучен модел"}
            </p>
            <button
              className="primary"
              onClick={() => {
                choose(v.id);
                location.hash = "studio";
              }}
            >
              <Mic />
              Отвори студиото
            </button>
          </section>
        ))}
        <section className="stack">
          <h2 className="row">
            <Headphones />
            Димитър · Piper
          </h2>
          <p>Външен базов модел за сравнение</p>
          {data.ready ? (
            <audio controls preload="none" src="/api/demo" />
          ) : (
            <small>Базовият модел не е достъпен.</small>
          )}
        </section>
      </div>
    </div>
  );
}

export function Import({ data, voice }: ScreenProps) {
  const client = useQueryClient();
  const prompts = data.prompts;
  const [files, setFiles] = useState<File[]>([]);
  const [csv, setCSV] = useState<File>();
  const [id, setId] = useState(prompts[0].id);
  const [spoken, setSpoken] = useState(prompts[0].spoken_text);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [errors, setErrors] = useState<string[]>([]);
  async function process() {
    setBusy(true);
    setStatus("");
    setErrors([]);
    let saved = 0,
      review = 0;
    try {
      const rows = csv
        ? Papa.parse<{ id: string; spoken_text: string }>(await csv.text(), {
            header: true,
            skipEmptyLines: true,
          })
        : null;
      if (
        rows &&
        (rows.errors.length ||
          !["id", "spoken_text"].every((k) => rows.meta.fields?.includes(k)))
      )
        throw new Error("Провери колоните id и spoken_text в CSV.");
      for (const file of files) {
        const key =
          files.length === 1 && !csv ? id : file.name.replace(/\.wav$/i, "");
        const target = prompts.find((p) => p.id === key);
        const text = rows
          ? rows.data.find((r) => r.id === key)?.spoken_text
          : files.length === 1
            ? spoken
            : target?.spoken_text;
        if (!target || !text?.trim()) {
          setErrors((a) => [...a, file.name + " — липсва реплика или текст."]);
          continue;
        }
        try {
          const r: Recording = await (
            await request("/recordings", upload(voice.id, key, text, file))
          ).json();
          saved++;
          if (!r.accepted) review++;
          setStatus("Запазени " + saved + " от " + files.length);
        } catch (e) {
          setErrors((a) => [...a, file.name + " — " + (e as Error).message]);
        }
      }
      setStatus(
        "Запазени записи — " +
          saved +
          ". За преглед в „Записи“ — " +
          review +
          ".",
      );
    } catch (e) {
      setErrors([(e as Error).message]);
    } finally {
      await client.invalidateQueries({ queryKey: ["state"] });
      setBusy(false);
    }
  }
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void process();
      }}
    >
      <p>
        За „{voice.name}“ избери само записи с разрешение за обучение. При
        групов импорт използвай името на репликата, например bg001.wav.
      </p>
      <label>
        Записи
        <input
          type="file"
          accept=".wav"
          multiple
          required
          onChange={(e) => setFiles(Array.from(e.target.files || []))}
        />
      </label>
      <label>
        CSV с колони id,spoken_text (по избор)
        <input
          type="file"
          accept=".csv"
          onChange={(e) => setCSV(e.target.files?.[0])}
        />
      </label>
      {files.length === 1 && !csv && (
        <>
          <label>
            Реплика
            <select
              value={id}
              onChange={(e) => {
                setId(e.target.value);
                setSpoken(
                  prompts.find((p) => p.id === e.target.value)!.spoken_text,
                );
              }}
            >
              {prompts.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.split === "train" ? "" : "Оценка · "}
                  {p.id} · {p.display_text}
                </option>
              ))}
            </select>
          </label>
          <label>
            Изговорен текст
            <textarea
              required
              value={spoken}
              onChange={(e) => setSpoken(e.target.value)}
            />
          </label>
        </>
      )}
      <small>
        Без CSV се използва текстът на избраните реплики. Нов приет запис заменя
        предишния за същата реплика в текущия набор.
      </small>
      <button className="primary" disabled={busy}>
        {busy ? "Импортиране…" : "Импортирай"}
      </button>
      <p role="status">{status}</p>
      {errors.map((error, i) => (
        <p role="alert" key={i}>
          {error}
        </p>
      ))}
    </form>
  );
}

function Take({ r }: { r: Recording }) {
  const action = useAction();
  const [spoken, setSpoken] = useState(r.spoken_text);
  const path = "/recordings/" + r.id;
  return (
    <section className="stack">
      <div className="row">
        <code>{r.prompt_id}</code>
        <strong>{r.accepted ? "Приет" : "За преглед"}</strong>
        <small>
          {r.duration.toLocaleString("bg", { maximumFractionDigits: 2 })} сек.
        </small>
        <button
          className="icon danger ml-auto"
          aria-label="Изтрий записа"
          disabled={action.isPending}
          onClick={() =>
            confirm(
              "Да изтрия ли този запис? Действието не може да се отмени.",
            ) && action.mutate([path, {}, "DELETE"])
          }
        >
          <Trash2 />
        </button>
      </div>
      <audio src={"/api" + path + "/audio"} preload="none" controls />
      <label>
        Изговорен текст
        <textarea value={spoken} onChange={(e) => setSpoken(e.target.value)} />
      </label>
      <small>Нормализиран текст · {r.normalized}</small>
      {r.issues.length > 0 && <p className="danger">{r.issues.join(" ")}</p>}
      {spoken !== r.spoken_text ? (
        <button
          disabled={action.isPending || !spoken.trim()}
          onClick={() =>
            action.mutate([path, { spoken_text: spoken.trim() }, "PATCH"])
          }
        >
          Запази корекцията
        </button>
      ) : (
        !r.accepted && (
          <button
            disabled={action.isPending}
            onClick={() =>
              confirm(
                "Провери ли звука и изговорения текст? Този запис ще замени предишния приет запис за репликата.",
              ) && action.mutate([path + "/accept"])
            }
          >
            Приеми след проверка
          </button>
        )
      )}
      <button
        onClick={() => {
          localStorage.setItem("prompt:" + r.voice_id, r.prompt_id);
          location.hash = "studio";
        }}
      >
        Запиши отново
      </button>
      {action.error && <p role="alert">{action.error.message}</p>}
    </section>
  );
}
export function Recordings({ data, voice }: ScreenProps) {
  const action = useAction();
  const [review, setReview] = useState(false);
  const records = data.recordings.filter((r) => r.voice_id === voice.id);
  const count = records.filter((r) => r.accepted).length;
  return (
    <div className="stack">
      <section className="stack">
        <div className="row flex-wrap justify-between">
          <h2>
            {voice.name} · {count} приети
          </h2>
          <button
            disabled={!count || action.isPending}
            onClick={() => action.mutate(["/datasets", { voice_id: voice.id }])}
          >
            <Database />
            Създай версия на корпуса
          </button>
        </div>
        <p>
          Провери произношението на числата и ударенията преди създаване на
          неизменяема версия.
        </p>
        <label className="row">
          <input
            type="checkbox"
            checked={review}
            onChange={(e) => setReview(e.target.checked)}
          />
          Само за преглед ({records.length - count})
        </label>
        {action.error && <p role="alert">{action.error.message}</p>}
        {action.isSuccess && (
          <p role="status">
            Корпусът е готов.{" "}
            <a className="underline" href="#training">
              Към обучение
            </a>
          </p>
        )}
      </section>
      {!records.length && (
        <a href="#studio" className="button">
          Запиши първата реплика
        </a>
      )}
      <div className="grid2">
        {records
          .filter((r) => !review || !r.accepted)
          .map((r) => (
            <Take r={r} key={r.id} />
          ))}
      </div>
    </div>
  );
}
