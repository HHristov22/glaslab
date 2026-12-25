import { memo, useEffect, useRef, useState } from "react";
import {
  Plus,
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock3,
  ListMusic,
  Mic,
  Pause,
  Play,
  RotateCcw,
  SkipForward,
  Square,
  AudioLines,
} from "lucide-react";
import {
  type ScreenProps,
  type Prompt,
  type Recording,
  nextPrompt,
  time,
  upload,
  useAction,
} from "./api";
import { Dialog } from "./Dialog";
import { useCapture } from "./capture";

// Decorative mesh while idle. Switch to measured peaks as soon as the recorder starts.
const Ribbon = memo(function Ribbon() {
  return (
    <svg
      aria-hidden
      className="ribbon"
      viewBox="0 0 760 150"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="wave">
          <stop stopColor="#9565fc" stopOpacity="0" />
          <stop offset=".18" stopColor="#ae7aff" />
          <stop offset=".43" stopColor="#987eff" />
          <stop offset=".6" stopColor="#7bb3ff" />
          <stop offset=".76" stopColor="#56e7d2" />
          <stop offset="1" stopColor="#56e7d2" stopOpacity="0" />
        </linearGradient>
      </defs>
      {Array.from({ length: 42 }, (_, i) => {
        const t = i / 41;
        const d = Array.from({ length: 191 }, (_, j) => {
          const x = j * 4;
          const a = Math.sin((x * Math.PI) / 760) ** 1.5;
          const y =
            75 +
            a *
              (Math.sin(x * 0.021 + t * 4) * 43 +
                Math.cos(x * 0.037 - t * 2) * 22 +
                Math.sin(x * 0.056 + t * 5) * 9);
          return (j ? "L" : "M") + x + " " + y.toFixed(2);
        }).join("");
        return (
          <path
            key={i}
            stroke="url(#wave)"
            opacity={0.3 + Math.abs(0.5 - t) * 0.65}
            fill="none"
            strokeWidth=".86"
            d={d}
          />
        );
      })}
    </svg>
  );
});
export function Studio({
  data,
  voice,
  setBusy,
}: ScreenProps & { setBusy: (busy: boolean) => void }) {
  const cursor = "prompt:" + voice.id;
  const [start] = useState(() => {
    const initial = localStorage.getItem(cursor);
    return data.prompts.find((p) => p.id === initial);
  });
  const [adding, setAdding] = useState(false);
  const create = useAction();
  const [group, setGroup] = useState(start?.split || "train");
  const prompts = data.prompts.filter((p) => p.split === group);
  const ids = new Set(prompts.map((p) => p.id));
  const takes = data.recordings.filter(
    (r) => r.voice_id === voice.id && r.accepted && ids.has(r.prompt_id),
  );
  const accepted = new Set(takes.map((r) => r.prompt_id));
  const [id, change] = useState(
    start?.id || nextPrompt(prompts, accepted, "") || prompts[0].id,
  );
  const prompt = prompts.find((p) => p.id === id) || prompts[0];
  const index = prompts.indexOf(prompt);
  const [clip, setClip] = useState<File>();
  const [text, setText] = useState(prompt.spoken_text);
  const [playing, setPlaying] = useState(false);
  const [issues, setIssues] = useState<string[]>([]);
  const [url, setUrl] = useState("");
  const player = useRef<HTMLAudioElement>(null);
  const queue = useRef<HTMLDivElement>(null);
  const save = useAction();
  const capture = useCapture(setClip);
  const live = capture.mode === "live",
    pending = capture.mode === "pending",
    locked = live || pending || save.isPending;
  const peak = capture.levels.at(-1) || 0;
  const complete = prompts.filter((p) => accepted.has(p.id)).length;
  const percent = Math.round((100 * complete) / prompts.length);
  const position = (id: string) => {
    localStorage.setItem(cursor, id);
    change(id);
    setText(data.prompts.find((p) => p.id === id)!.spoken_text);
    setIssues([]);
    setClip(undefined);
    save.reset();
  };
  const move = (id?: string) => {
    if (
      !locked &&
      id &&
      (!clip || confirm("Да премахна ли непрегледания запис?"))
    )
      position(id);
  };
  const skip = () =>
    move(
      nextPrompt(prompts, accepted, id) ||
        prompts[(index + 1) % prompts.length].id,
    );
  useEffect(() => {
    setBusy(locked || !!clip);
    return () => setBusy(false);
  }, [locked, clip, setBusy]);
  useEffect(() => {
    const row = queue.current?.querySelector<HTMLElement>("[aria-current]");
    if (queue.current && row) queue.current.scrollTop = row.offsetTop;
  }, [id]);
  useEffect(() => {
    if (!clip) {
      setUrl("");
      return;
    }
    const src = URL.createObjectURL(clip);
    setUrl(src);
    return () => URL.revokeObjectURL(src);
  }, [clip]);
  function record() {
    if (live || pending) {
      capture.stop();
      return;
    }
    if (save.isPending) return;
    player.current?.pause();
    setPlaying(false);
    setClip(undefined);
    setIssues([]);
    save.reset();
    void capture.start();
  }
  function play() {
    if (!clip || !player.current) return;
    if (playing) player.current.pause();
    else
      void player.current
        .play()
        .catch(() =>
          setIssues(["Не успях да възпроизведа записа. Опитай отново."]),
        );
  }
  function accept() {
    if (!clip || locked || !text.trim()) return;
    save.mutate(["/recordings", upload(voice.id, id, text, clip)], {
      onSuccess: (r: Recording) => {
        player.current?.pause();
        setClip(undefined);
        setPlaying(false);
        if (!r.accepted) {
          setIssues(r.issues);
          return;
        }
        accepted.add(id);
        position(nextPrompt(prompts, accepted, id) || id);
      },
    });
  }
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        e.repeat ||
        e.ctrlKey ||
        e.altKey ||
        e.metaKey ||
        document.querySelector("dialog[open]") ||
        (e.target as HTMLElement)?.closest("input,textarea,select,a,audio") ||
        ((e.target as HTMLElement)?.closest("button") &&
          (e.code === "Space" || e.code === "Enter"))
      )
        return;
      const action = (
        {
          Space: clip ? play : record,
          KeyP: play,
          KeyR: clip ? record : undefined,
          Enter: accept,
          ArrowRight: skip,
        } as Record<string, (() => void) | undefined>
      )[e.code];
      if (action) {
        e.preventDefault();
        action();
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  return (
    <div className="studio">
      <div className="stack">
        <section className="deck">
          <div className="row justify-between">
            <span className="tag">
              <AudioLines />
              Реплика {index + 1} от {prompts.length}
            </span>
            <div className="row">
              <button
                className="icon"
                aria-label="Предишна реплика"
                disabled={locked || index === 0}
                onClick={() => move(prompts[index - 1].id)}
              >
                <ChevronLeft />
              </button>
              <button
                className="icon"
                aria-label="Следваща реплика"
                disabled={locked || index === prompts.length - 1}
                onClick={() => move(prompts[index + 1].id)}
              >
                <ChevronRight />
              </button>
            </div>
          </div>
          <div className="script" aria-live="polite">
            <p>{prompt.display_text}</p>
            {prompt.spoken_text !== prompt.display_text && (
              <small>Прочети „{prompt.spoken_text}“</small>
            )}
          </div>
          {live || clip ? (
            <div className="levels">
              {Array.from({ length: 160 }, (_, i) => (
                <i
                  key={i}
                  style={{
                    height:
                      Math.max(
                        2,
                        Math.sqrt(capture.levels.at(i - 160) || 0) * 100,
                      ) + "%",
                  }}
                />
              ))}
            </div>
          ) : (
            <Ribbon />
          )}
          <div className="timer">
            {time(live || clip ? capture.elapsed : 0)}
            <span>
              .
              {String(
                Math.floor(100 * (live || clip ? capture.elapsed % 1 : 0)),
              ).padStart(2, "0")}
            </span>
          </div>
          {capture.error && <p role="alert">{capture.error}</p>}
          {save.error && <p role="alert">{save.error.message}</p>}
          {!!issues.length && (
            <p role="alert">
              {issues.join(" ")} Повтори репликата или я прегледай в „Записи“.
            </p>
          )}
          {clip && (
            <label className="mt-4">
              Изговорен текст
              <input value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          )}
          <audio
            src={url || undefined}
            ref={player}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
          />
          <div className="transport">
            <button
              key={clip ? "retry" : "unavailable"}
              className="ghost"
              disabled={!clip || locked}
              onClick={clip ? record : play}
            >
              {clip ? (
                <>
                  <RotateCcw />
                  Повтори
                </>
              ) : (
                <>
                  <Play />
                  Чуй
                </>
              )}
            </button>
            <button
              className={"main-btn " + (live ? "stop" : "primary")}
              disabled={save.isPending}
              onClick={clip ? play : record}
            >
              {live ? (
                <>
                  <Square fill="currentColor" />
                  Спри
                </>
              ) : pending ? (
                "Отказ"
              ) : clip ? (
                playing ? (
                  <>
                    <Pause />
                    Пауза
                  </>
                ) : (
                  <>
                    <Play />
                    Чуй
                  </>
                )
              ) : (
                <>
                  <Mic />
                  Запиши
                </>
              )}
              {!clip && !pending && <kbd>Space</kbd>}
            </button>
            {clip ? (
              <button
                className="accept"
                disabled={locked || !text.trim()}
                onClick={accept}
              >
                <Check />
                {save.isPending ? "Проверка…" : "Приеми"}
              </button>
            ) : (
              <button className="ghost" disabled={locked} onClick={skip}>
                Пропусни
                <SkipForward />
              </button>
            )}
          </div>
          {clip && (
            <button
              className="ghost mx-auto mt-3"
              disabled={locked}
              onClick={skip}
            >
              Пропусни
              <SkipForward />
            </button>
          )}
        </section>
        <section className="device">
          <label>
            <span className="row">
              <Mic />
              Микрофон
            </span>
            <select
              disabled={locked}
              value={capture.device}
              onChange={(e) => capture.selectDevice(e.target.value)}
            >
              <option value="">Системен микрофон</option>
              {capture.devices.map((d, i) => (
                <option key={d.deviceId} value={d.deviceId}>
                  {d.label || "Микрофон " + (i + 1)}
                </option>
              ))}
            </select>
          </label>
          <div>
            <div className="row justify-between">
              Входно ниво
              <small>
                {live && peak > 0 ? Math.round(20 * Math.log10(peak)) : "−∞"} dB
              </small>
            </div>
            <div className="meter">
              {Array.from({ length: 32 }, (_, i) => (
                <i
                  key={i}
                  className={
                    live && 20 * Math.log10(peak) > -60 + (i * 60) / 32
                      ? "lit"
                      : ""
                  }
                />
              ))}
            </div>
          </div>
        </section>
      </div>
      <div className="stack">
        <section className="progress">
          <div className="row justify-between">
            <h2>Напредък</h2>
            <strong>{percent}%</strong>
          </div>
          <div className="track">
            <i style={{ width: percent + "%" }} />
          </div>
          <div className="row justify-between">
            <span>{complete} приети</span>
            <span>{prompts.length - complete} остават</span>
          </div>
          <div className="row duration">
            <Clock3 />
            Приети минути
            <b className="ml-auto">
              {time(takes.reduce((s, t) => s + t.duration, 0))}
            </b>
          </div>
        </section>
        <section className="queue">
          <h2 className="row">
            <ListMusic />
            Реплики
            <button
              className="icon ml-auto"
              aria-label="Добави реплика"
              title="Добави реплика"
              disabled={locked || !!clip}
              onClick={() => setAdding(true)}
            >
              <Plus />
            </button>
          </h2>
          <select
            aria-label="Набор реплики"
            disabled={locked || !!clip}
            value={group}
            onChange={(e) => {
              const split = e.target.value as Prompt["split"];
              setGroup(split);
              position(data.prompts.find((p) => p.split === split)!.id);
            }}
          >
            <option value="train">За обучение</option>
            <option value="validation">За валидация</option>
            <option value="test">За тест</option>
          </select>
          {adding && (
            <Dialog
              close={() => setAdding(false)}
              title="Нова тренировъчна реплика"
            >
              <form
                className="stack"
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  const display_text = String(f.get("display_text")).trim();
                  create.mutate(
                    [
                      "/prompts",
                      {
                        voice_id: voice.id,
                        display_text,
                        spoken_text:
                          String(f.get("spoken_text")).trim() || display_text,
                      },
                    ],
                    {
                      onSuccess: (p: Prompt) => {
                        setGroup("train");
                        change(p.id);
                        setText(p.spoken_text);
                        localStorage.setItem(cursor, p.id);
                        setAdding(false);
                        setIssues([]);
                        save.reset();
                      },
                    },
                  );
                }}
              >
                <label>
                  Текст на репликата
                  <textarea required name="display_text" maxLength={500} />
                </label>
                <label>
                  Произношение с думи (ако е различно)
                  <textarea name="spoken_text" maxLength={500} />
                </label>
                {create.error && <p role="alert">{create.error.message}</p>}
                <button className="primary" disabled={create.isPending}>
                  Добави
                </button>
              </form>
            </Dialog>
          )}
          <div ref={queue} className="scroll">
            {prompts.map((p, i) => (
              <button
                key={p.id}
                disabled={locked}
                aria-current={id === p.id || undefined}
                onClick={() => move(p.id)}
              >
                <b>
                  {accepted.has(p.id) ? (
                    <Check />
                  ) : (
                    String(i + 1).padStart(2, "0")
                  )}
                </b>
                <span>{p.display_text}</span>
                {p.id === id && <ArrowRight />}
              </button>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
