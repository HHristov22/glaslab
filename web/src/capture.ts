import { useEffect, useRef, useState } from "react";

export function micFailure(error: unknown) {
  switch ((error as Error).name) {
    case "NotAllowedError":
      return "Браузърът няма достъп до микрофона. Разреши достъпа от настройките на сайта и опитай отново.";
    case "OverconstrainedError":
    case "NotFoundError":
      return "Няма достъпен микрофон. Свържи устройство и го избери от списъка.";
    case "NotReadableError":
      return "Микрофонът е зает. Провери дали друга програма го използва.";
    default:
      return "Записът не започна. Провери микрофона или отвори студиото в актуална версия на Chrome или Safari.";
  }
}

export function useCapture(onFile: (file: File) => void) {
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [device, setDevice] = useState(
    localStorage.getItem("microphone") || "",
  );
  const [mode, setMode] = useState<"ready" | "pending" | "live">("ready");
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [levels, setLevels] = useState<number[]>([]);
  const release = useRef(() => {});
  const token = useRef(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const list = async () => {
    try {
      const inputs = (await navigator.mediaDevices.enumerateDevices()).filter(
        (d) => d.kind === "audioinput" && d.deviceId,
      );
      setDevices(inputs);
      setDevice((old) => (inputs.some((d) => d.deviceId === old) ? old : ""));
    } catch {
      setError(
        "Списъкът с микрофони не е достъпен. Провери разрешенията на сайта.",
      );
    }
  };
  useEffect(() => {
    void list();
    navigator.mediaDevices?.addEventListener("devicechange", list);
    return () => {
      ++token.current;
      release.current();
      navigator.mediaDevices?.removeEventListener("devicechange", list);
    };
  }, []);
  async function start() {
    setError("");
    setMode("pending");
    setElapsed(0);
    setLevels([]);
    const key = ++token.current;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: device ? { exact: device } : undefined,
          channelCount: 1,
          autoGainControl: false,
          echoCancellation: false,
          noiseSuppression: false,
        },
      });
      const close = () => stream.getTracks().forEach((t) => t.stop());
      if (key !== token.current) {
        close();
        return;
      }
      release.current = close;
      void list();
      const audio = new AudioContext();
      let frame = 0;
      let timer = 0;
      release.current = () => {
        cancelAnimationFrame(frame);
        clearTimeout(timer);
        close();
        void audio.close();
        release.current = () => {};
      };
      const analyser = audio.createAnalyser();
      analyser.fftSize = 2048;
      audio.createMediaStreamSource(stream).connect(analyser);
      const samples = new Float32Array(analyser.fftSize);
      const mimeType = [
        "audio/webm;codecs=opus",
        "audio/ogg;codecs=opus",
        "audio/mp4",
      ].find((t) => MediaRecorder.isTypeSupported(t));
      const rec = new MediaRecorder(stream, mimeType ? { mimeType } : {});
      recorder.current = rec;
      const chunks: Blob[] = [];
      rec.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      rec.onerror = () => {
        if (token.current === key) {
          ++token.current;
          release.current();
          setMode("ready");
          setError("Записът прекъсна. Провери микрофона и повтори репликата.");
        }
      };
      rec.onstop = () => {
        if (key !== token.current) return;
        release.current();
        setMode("ready");
        if (!chunks.length) {
          setError("Записът е празен. Повтори репликата.");
          return;
        }
        const type = chunks[0].type || rec.mimeType;
        onFile(
          new File(
            chunks,
            ["take", type.split("/")[1].split(";")[0]].join("."),
            { type },
          ),
        );
      };
      rec.start();
      timer = window.setTimeout(() => {
        if (rec.state === "recording") rec.stop();
      }, 59000);
      setMode("live");
      const from = performance.now();
      let last = 0;
      function draw(now: number) {
        if (now - last > 45) {
          analyser.getFloatTimeDomainData(samples);
          const peak = samples.reduce(
            (max, sample) => Math.max(max, Math.abs(sample)),
            0,
          );
          setLevels((a) => [...a.slice(-159), peak]);
          setElapsed((now - from) / 1000);
          last = now;
        }
        frame = requestAnimationFrame(draw);
      }
      frame = requestAnimationFrame(draw);
    } catch (error) {
      if (key === token.current) {
        release.current();
        setMode("ready");
        setError(micFailure(error));
      }
    }
  }
  function stop() {
    if (mode === "pending") {
      ++token.current;
      setMode("ready");
      release.current();
    } else if (recorder.current?.state === "recording") recorder.current.stop();
  }
  return {
    devices,
    device,
    selectDevice: (id: string) => {
      setDevice(id);
      localStorage.setItem("microphone", id);
    },
    mode,
    elapsed,
    error,
    levels,
    start,
    stop,
  };
}
