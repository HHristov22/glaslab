import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ArrowUpRight,
  AudioLines,
  Database,
  ExternalLink,
  FileClock,
  Layers,
  Play,
  Search,
} from "lucide-react";
import { request, time } from "./api";
import {
  eligibleIds,
  filters,
  group,
  matching,
  statusLabels,
  type Catalog,
  type SourceItem,
  type Filter,
} from "./catalog";

type Choose = (id: string, revision?: string) => void;

function Card({
  item,
  choose,
  start,
  locked,
}: {
  item: SourceItem;
  choose: Choose;
  start: (ids: string[], limit?: number) => void;
  locked: boolean;
}) {
  const { status, voice_id, revision } = item;
  const [effect, setEffect] = useState(false);
  const [cap, setCap] = useState(0);
  const progress = item.limit > 0;
  const completed = status === "completed";
  const retry = status === "failed" && !item.job_id;
  const link = item.url && /^https?:\/\//i.test(item.url);
  return (
    <section
      aria-label={item.name}
      className={"dataset-card stack " + group(status)}
    >
      <div className="row flex-wrap">
        <span className="dataset-icon">
          {status === "waiting" ? (
            <FileClock />
          ) : completed ? (
            <AudioLines />
          ) : (
            <Database />
          )}
        </span>
        <h2>{item.name}</h2>
        <span className={"source-badge " + status}>{statusLabels[status]}</span>
      </div>
      <p>{item.description}</p>
      <div className="source-origin row">
        {link ? (
          <a
            href={item.url!}
            target="_blank"
            rel="noopener noreferrer"
            className="row"
          >
            {item.source}
            <ExternalLink />
          </a>
        ) : (
          <span>{item.source}</span>
        )}
        {item.license && <small>{item.license}</small>}
      </div>
      {item.reason && (
        <p className={status === "failed" ? "danger" : "source-reason"}>
          {item.reason}
        </p>
      )}
      {status !== "waiting" && (
        <div className="source-progress">
          <div className="row justify-between flex-wrap">
            <span>
              Приети записи{" "}
              <b>
                {item.accepted}
                {progress && " / " + item.limit}
              </b>
            </span>
            <span>{time(item.seconds)} мин.</span>
          </div>
          {progress && (
            <div className="track">
              <i
                style={{
                  width:
                    Math.min(100, (100 * item.accepted) / item.limit) + "%",
                }}
              />
            </div>
          )}
          {item.step != null && <small>Стъпка {item.step}</small>}
        </div>
      )}
      {(completed || status === "available") && item.preview && (
        <div className="source-audio">
          <small>
            {completed ? "Проба от обучения модел" : "Проба от източника"}
          </small>
          <audio
            key={revision}
            aria-label={"Проба на " + item.name}
            src={effect && item.styled ? item.styled : item.preview}
            controls
            preload="metadata"
          />
          {item.styled && (
            <label className="row mt-2">
              <input
                type="checkbox"
                checked={effect}
                onChange={(e) => setEffect(e.target.checked)}
              />
              Ефект за персонажа
            </label>
          )}
          {effect && (
            <small>
              Допълнителна обработка само за прослушване. Не е част от ONNX.
            </small>
          )}
        </div>
      )}
      {(completed || retry || status === "available") && (
        <label className="row source-limit">
          Записи за следващото обучение
          <select
            aria-label={"Брой записи за " + item.name}
            value={cap || item.limit}
            disabled={locked}
            onChange={(e) => setCap(Number(e.target.value))}
          >
            {Array.from(new Set([item.limit, 24, 32, 64, 96, 128, 192]))
              .sort((a, b) => a - b)
              .map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
          </select>
        </label>
      )}
      <div className="row flex-wrap mt-auto dataset-actions">
        {(status === "available" || retry || completed) && (
          <button
            className={completed ? "" : "accept"}
            disabled={locked}
            onClick={() => start([item.id], cap || item.limit)}
          >
            <Play />
            {retry
              ? "Опитай отново"
              : completed
                ? "Обучи отново"
                : "Започни обучение"}
          </button>
        )}
        {voice_id && item.job_id && (
          <a
            href="#training"
            onClick={() => choose(voice_id)}
            className="button"
          >
            {["stopped", "failed"].includes(status)
              ? "Към възобновяване"
              : "Сесии"}
            <ArrowUpRight />
          </a>
        )}
        {voice_id && completed && revision && (
          <a
            href="#compare"
            onClick={() => choose(voice_id, revision)}
            className="button accept"
          >
            Сравни
            <ArrowUpRight />
          </a>
        )}
      </div>
    </section>
  );
}

export function DataLibrary({ choose }: { choose: Choose }) {
  const client = useQueryClient();
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const catalog = useQuery<Catalog>({
    queryKey: ["library"],
    queryFn: async () => (await request("/library")).json(),
    refetchInterval: 3500,
    retry: 1,
  });
  const start = useMutation({
    mutationFn: async (payload: { ids: string[]; limit?: number }) => {
      await request("/library/start", payload);
    },
    onSuccess: async () => {
      await Promise.all(
        ["state", "library"].map((key) =>
          client.invalidateQueries({ queryKey: [key] }),
        ),
      );
    },
  });
  const data = catalog.data;
  if (!data)
    return catalog.error ? (
      <div>
        <p role="alert">Библиотеката не е достъпна. {catalog.error.message}</p>
        <button onClick={() => catalog.refetch()}>Опитай отново</button>
      </div>
    ) : (
      <p>Зареждане на библиотеката…</p>
    );
  const all = eligibleIds(data.items);
  const shown = matching(data.items, filter, query);
  const locked = start.isPending || data.busy || !!catalog.error;
  return (
    <div className="stack source-library">
      <section className="dataset-top row">
        <div className="flex-1">
          <h2 className="row">
            <Layers />
            Автоматично обучение
          </h2>
          <p>
            GlasLab подготвя записите и обучава всеки глас поотделно. Само
            гласовете с разрешени данни влизат в опашката. След прослушване ти
            избираш кои версии да активираш.
          </p>
        </div>
        <button
          className="primary"
          disabled={locked || !all.length}
          onClick={() => start.mutate({ ids: all })}
        >
          <Play />
          {start.isPending
            ? "Изпращане…"
            : data.busy
              ? "Подготовка…"
              : "Обучи всички налични (" + all.length + ")"}
        </button>
      </section>
      <p className="dataset-note">
        Дядо Коледа, Елф, Орион и Искра използват записи на един и същ говорител
        с променена височина на гласа и темпо.
      </p>
      {catalog.error && (
        <p role="alert">
          Връзката с библиотеката прекъсна. Данните може да са остарели.
        </p>
      )}
      {start.error && <p role="alert">{start.error.message}</p>}
      {start.isSuccess && <p role="status">Заявката за обучение е приета.</p>}
      <div className="row dataset-toolbar">
        <div role="group" aria-label="Състояние" className="row flex-wrap">
          {(Object.keys(filters) as Filter[]).map((key) => (
            <button
              key={key}
              aria-pressed={filter === key}
              onClick={() => setFilter(key)}
            >
              {filters[key]}{" "}
              <span>{matching(data.items, key, query).length}</span>
            </button>
          ))}
        </div>
        <label className="source-search">
          <Search />
          <input
            aria-label="Търси глас или източник"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Глас или източник"
          />
        </label>
      </div>
      <div className="grid2 source-grid">
        {shown.map((item) => (
          <Card
            key={item.id}
            item={item}
            choose={choose}
            start={(ids, limit) => start.mutate({ ids, limit })}
            locked={locked}
          />
        ))}
      </div>
      {!shown.length && (
        <p className="muted text-center py-8">Няма гласове по тези критерии.</p>
      )}
    </div>
  );
}
