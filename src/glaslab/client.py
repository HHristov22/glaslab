"""Public Python interface for local synthesis."""

from pathlib import Path

from .downloader import ensure_model
from .engine import Engines
from .schemas import Speech
from .voices import LOOKUP, MODEL_NAMES, VOICES


class GlasLab:
    """Reuse a client to keep the voices you use loaded in memory."""

    def __init__(self, cache_dir: str | Path | None = None, *, offline: bool = False):
        self._engine = Engines(cache_dir, offline)

    @property
    def cache_dir(self) -> Path:
        return self._engine.root

    @staticmethod
    def voices() -> list[dict[str, str]]:
        return [dict(id=v.id, name=v.name, gender=v.gender, language="bg") for v in VOICES]

    def download(self, voice: str | None = None) -> Path:
        """Fetch and verify one voice, or all voices when voice is omitted."""
        if voice is not None and voice not in LOOKUP:
            raise ValueError("Непознат глас.")
        selected = MODEL_NAMES if voice is None else LOOKUP[voice].models
        for name in selected:
            ensure_model(name, self.cache_dir, self._engine.offline)
        return self.cache_dir

    def generate(self, text: str, voice: str = "yavor", *, format: str = "mp3", **options) -> bytes:
        """Return encoded audio bytes, without writing the speech to disk."""
        request = Speech(text=text, voice=voice, format=format, **options)
        return self._engine.render(request, self._engine.prepare(request))

    def speak(
        self, text: str, voice: str = "yavor", output: str | Path = "speech.mp3", **options
    ) -> Path:
        """Write audio using the output extension as format and return its path."""
        path = Path(output).expanduser()
        fmt = path.suffix[1:].lower()
        if fmt not in ("mp3", "wav", "opus", "pcm") or options.pop("format", fmt) != fmt:
            raise ValueError("Избери съвпадащ формат и разширение .mp3, .wav, .opus или .pcm.")
        data = self.generate(text, voice, format=fmt, **options)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path
