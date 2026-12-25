"""Smoke-test a candidate using only CPU inference in a clean process."""

import json
import sys
import time
from pathlib import Path

import numpy as np
from piper_tts import PiperVoice


def probe(path):
    model = PiperVoice.load(path, use_cuda=False)
    started = time.monotonic()
    chunks = list(model.synthesize("Пред прозореца кацнаха две врабчета."))
    elapsed = time.monotonic() - started
    signal = np.concatenate([c.audio_float_array for c in chunks])
    duration = signal.size / model.config.sample_rate
    if (
        model.config.sample_rate != 22050
        or not 0.1 < duration < 60
        or not np.isfinite(signal).all()
        or np.max(np.abs(signal)) < 1e-5
    ):
        raise ValueError("Invalid synthesized signal")
    return {
        "duration": duration,
        "latency": elapsed,
        "rtf": elapsed / duration,
        "provider": model.session.get_providers()[0],
    }


if __name__ == "__main__":
    print(json.dumps(probe(Path(sys.argv[1]))))
