import { Dialog } from "./Dialog";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import {
  UsersRound,
  LibraryBig,
  Mic2,
  Files,
  BrainCircuit,
  Columns2,
  PackageOpen,
  ChevronsUpDown,
  Keyboard,
  Upload,
  HardDrive,
  Plus,
  Menu,
  ShieldCheck,
} from "lucide-react";
import { request, type State } from "./api";
import { DataLibrary } from "./DataLibrary";
import { Studio } from "./Studio";
import { Import, Recordings, Voices } from "./Library";
import { Training, Compare, Publish } from "./Models";
import "@fontsource-variable/manrope";
import "./app.css";

const pages = [
  ["voices", "Гласове", UsersRound],
  ["studio", "Студио", Mic2],
  ["recordings", "Записи", Files],
  ["library", "Библиотека с данни", LibraryBig],
  ["training", "Обучение", BrainCircuit],
  ["compare", "Сравнение", Columns2],
  ["publish", "Публикуване", PackageOpen],
] as const;
function getPage() {
  return pages.find((p) => p[0] === location.hash.slice(1)) || pages[1];
}
function App() {
  const [page, setPage] = useState(getPage);
  const [voiceId, setVoiceId] = useState(
    localStorage.getItem("voice") || "hristo_bg",
  );
  const [preferredRevision, setPreferredRevision] = useState<string>();
  const [drawer, setDrawer] = useState(false);
  const [modal, setModal] = useState("");
  const [busy, setBusy] = useState(false);
  const [slug, label] = page;
  const state = useQuery<State>({
    queryKey: ["state"],
    queryFn: async () => (await request("/state")).json(),
    refetchInterval: 4000,
    retry: 1,
  });
  useEffect(() => {
    function navigate() {
      if (busy) {
        history.replaceState(null, "", "#studio");
        return;
      }
      setDrawer(false);
      setPage(getPage());
      setModal("");
      window.scrollTo(0, 0);
    }
    function leave(event: BeforeUnloadEvent) {
      if (busy) {
        event.preventDefault();
        event.returnValue = true;
      }
    }
    window.addEventListener("hashchange", navigate);
    window.addEventListener("beforeunload", leave);
    return () => {
      window.removeEventListener("hashchange", navigate);
      window.removeEventListener("beforeunload", leave);
    };
  }, [busy]);
  function choose(id: string, revision?: string) {
    setPreferredRevision(revision);
    localStorage.setItem("voice", id);
    setVoiceId(id);
    setDrawer(false);
  }
  const data = state.data;
  if (!data)
    return (
      <main className="p-10">
        {state.error ? (
          <>
            <p role="alert">Няма връзка с локалния сървър.</p>
            <button onClick={() => state.refetch()}>Опитай отново</button>
          </>
        ) : (
          "Зареждане на студиото…"
        )}
      </main>
    );
  const voice = data.voices.find((v) => v.id === voiceId) || data.voices[0];
  const close = () => setModal("");
  const props = {
    data: {
      ...data,
      prompts: data.prompts.filter(
        (p) => !p.voice_id || p.voice_id === voice?.id,
      ),
    },
    voice,
  };
  return (
    <div className="shell">
      {drawer && (
        <button
          className="shade"
          aria-label="Затвори менюто"
          onClick={() => setDrawer(false)}
        />
      )}
      <aside className={drawer ? "open" : ""}>
        <div className="logo">
          <img src="/mark.svg" alt="" />
          GlasLab
        </div>
        {voice && (
          <div className="switch">
            <span className="avatar">{voice.avatar || voice.name[0]}</span>
            <div className="min-w-0 flex-1">
              <strong className="block truncate">{voice.name}</strong>
              <small>Български</small>
            </div>
            <ChevronsUpDown />
            <select
              aria-label="Избери глас"
              disabled={busy}
              value={voice.id}
              onChange={(e) =>
                e.target.value === "+"
                  ? (location.hash = "voices")
                  : choose(e.target.value)
              }
            >
              {data.voices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} · {v.id}
                </option>
              ))}
              <option value="+">Управлявай гласовете</option>
            </select>
          </div>
        )}
        <nav>
          {pages.map(([id, name, Icon], i) => (
            <div key={id}>
              {i === 0 && <h3>Работна среда</h3>}
              {id === "library" && <h3>Модели</h3>}
              <a
                href={"#" + id}
                aria-current={id === slug ? "page" : undefined}
                aria-disabled={busy}
                onClick={(e) => {
                  if (busy) e.preventDefault();
                  setDrawer(false);
                }}
              >
                <Icon />
                {name}
              </a>
            </div>
          ))}
        </nav>
        <div className="local mt-auto">
          <div className="row">
            <HardDrive />
            Локален сървър
            <i className={state.error ? "offline" : ""} />
          </div>
          <small>
            {state.error ? "Връзката прекъсна" : "127.0.0.1 · На устройството"}
          </small>
        </div>
      </aside>
      <main>
        <header className="row">
          <button
            className="menu icon"
            aria-label="Меню"
            onClick={() => setDrawer(true)}
          >
            <Menu />
          </button>
          <h1>{slug === "studio" ? "Записващо студио" : label}</h1>
          {slug === "studio" && (
            <button
              className="icon"
              title="Клавишни комбинации"
              aria-label="Клавишни комбинации"
              onClick={() => setModal("keys")}
            >
              <Keyboard />
            </button>
          )}
          {voice && ["recordings", "studio"].includes(slug) && (
            <button disabled={busy} onClick={() => setModal("upload")}>
              <Upload />
              Импорт<span className="hidden sm:inline">на WAV</span>
            </button>
          )}
          {slug === "voices" && (
            <button className="primary" onClick={() => setModal("new")}>
              <Plus />
              Нов глас
            </button>
          )}
        </header>
        {state.error && (
          <p role="alert">
            Връзката със сървъра прекъсна. Показани са последните получени
            данни.
          </p>
        )}
        <div key={voice?.id}>
          {slug === "library" && <DataLibrary choose={choose} />}
          {(slug === "voices" || (!voice && slug !== "library")) && (
            <Voices
              {...props}
              choose={choose}
              create={modal === "new"}
              close={close}
            />
          )}
          {voice && slug === "studio" && (
            <Studio {...props} setBusy={setBusy} />
          )}
          {voice && slug === "recordings" && <Recordings {...props} />}
          {voice && slug === "training" && <Training {...props} />}
          {voice && slug === "compare" && (
            <Compare {...props} preferredRevision={preferredRevision} />
          )}
          {voice && slug === "publish" && <Publish {...props} />}
        </div>
        {modal === "keys" && (
          <Dialog close={close} title="Клавишни комбинации">
            {[
              ["Интервал", "Запиши или спри"],
              ["P", "Чуй или паузирай"],
              ["R", "Повтори"],
              ["Enter", "Приеми"],
              ["→", "Пропусни"],
            ].map(([key, text]) => (
              <div key={key} className="row justify-between py-2">
                {text}
                <kbd>{key}</kbd>
              </div>
            ))}
          </Dialog>
        )}
        {modal === "upload" && voice && (
          <Dialog close={close} title="Импорт на WAV">
            <Import {...props} />
          </Dialog>
        )}
        <footer className="row">
          <ShieldCheck />
          Записите и моделите остават на този компютър.
        </footer>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={new QueryClient()}>
    <App />
  </QueryClientProvider>,
);
