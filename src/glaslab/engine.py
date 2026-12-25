import re
from threading import Lock

import numpy as np

from .audio import encode, lively_phrase, process
from .downloader import cache_directory, ensure_model
from .ivo import blend
from .runtime import load_runtime
from .voices import LOOKUP


def phrases(req):
    # Bound model inputs even for long paragraphs without punctuation.
    result = []
    for paragraph in re.split(r"\n\s*\n", req.text):
        for index, s in enumerate(re.split(r"(?<=[.!?…])\s+", paragraph.strip())):
            if not s:
                continue
            pause = (req.sentence_pause_ms if index else req.paragraph_pause_ms) if result else 0
            while len(s) > 300:
                cut = max(m.start() for m in re.finditer(r"\s", s[:301]))
                result.append((s[:cut], pause))
                s = s[cut:].lstrip()
                pause = 0
            result.append((s, pause))
    if len(result) > 120:
        raise ValueError("too many phrases")
    return result


class Engines:
    def __init__(self, cache_dir=None, offline=False, *, threads=3):
        self.threads = threads
        self.lock = Lock()
        self.root = cache_directory(cache_dir)
        self.offline = offline
        self.models = {}

    def load(self, name):
        if name in self.models:
            return
        with self.lock:
            if name in self.models:
                return
            files = ensure_model(name, self.root, self.offline)
            runtime = load_runtime(name, self.root, files)
            directory = self.root / name
            options = {} if name == "bgmtts" else {"small": name != "bgmtts3_fast"}
            self.models[name] = runtime.TTS(model_dir=directory, threads=self.threads, **options)

    def prepare(self, req):
        items = phrases(req)
        voice = LOOKUP[req.voice]
        for model in voice.models:
            self.load(model)
        if not (voice.lift or voice.guide):
            return items
        parts = []
        for line, pause in items:
            # Give a two-line rhyme a short beat before its punchline.
            halves = re.split(r",\s+|\n+", line)
            if len(halves) != 2 or min(map(len, halves)) < 10:
                halves = [line]
            for i, half in enumerate(halves):
                if i == 0 and len(halves) == 2:
                    half += ","
                parts.append((half, (133 if voice.guide else 150) if i else pause))
        if len(parts) > 120:
            raise ValueError("too many phrases")
        return parts

    def chunk(self, req, part):
        text, pause = part
        voice = LOOKUP[req.voice]
        model = self.models[voice.model]
        with self.lock:
            if voice.guide:
                guide = LOOKUP[voice.guide]
                base = model.synth(text, voice=voice.speaker, speed=voice.tempo)
                ref = self.models[guide.model].synth(text, voice=guide.speaker)
                guide_req = req.model_copy(
                    update={
                        "voice": guide.id,
                        "pitch": guide.lift,
                        "speed": guide.tempo,
                        "volume_db": 0,
                    }
                )
                raw = process(lively_phrase(ref, 24000), 24000, 0, guide_req)
                reference = np.frombuffer(raw, dtype="<i2").astype(float) / 32768
                data = blend(base, reference, closing=not text.endswith(","))
            elif voice.model == "bgmtts3":
                data = model.synth(
                    text, voice=voice.speaker, melody=voice.melody, speed=voice.tempo
                )
            else:
                data = model.synth(text, voice=voice.speaker)
        if voice.lift:
            data = lively_phrase(data, 24000)
            req = req.model_copy(
                update={"pitch": req.pitch + voice.lift, "speed": req.speed * voice.tempo}
            )
        return process(data, 24000, pause, req)

    def render(self, req, items):
        buf = bytearray()
        for part in items:
            buf.extend(self.chunk(req, part))
            if len(buf) > 48_000 * 600:
                raise ValueError("duration")
        return encode(bytes(buf), req.format)
