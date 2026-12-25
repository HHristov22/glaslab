"""Blend Ivo's natural phrasing with Niki's intonation for the same text."""

from threading import Lock

import numpy as np
import parselmouth as pm
from parselmouth.praat import call

_praat_lock = Lock()
_kernel = np.exp(-0.5 * (np.arange(-8, 9) / 2) ** 2)
_kernel /= _kernel.sum()


def _trim(data):
    samples = data.reshape(-1)
    active = np.flatnonzero(np.abs(samples) > 0.007)
    if not active.size:
        raise ValueError("silent phrase")
    return pm.Sound(samples[max(0, active[0] - 1300) : active[-1] + 1800], 24000)


def _contour(sound):
    pitch = sound.to_pitch(time_step=0.01, pitch_floor=65, pitch_ceiling=265)
    hz = pitch.selected_array["frequency"]
    voiced = hz > 0
    if not voiced.any():
        return np.zeros(160)
    curve = np.interp(
        np.linspace(0, 1, 160), pitch.xs()[voiced] / sound.duration, np.log2(hz[voiced])
    )
    smooth = np.convolve(np.pad(curve, 8, mode="symmetric"), _kernel, mode="valid")
    return smooth - np.median(smooth)


def blend(base, reference, *, closing):
    with _praat_lock:
        sound, guide = _trim(base), _trim(reference)
        audio = sound.values[0]
        if min(sound.duration, guide.duration) >= 0.1:
            stretch = np.clip(guide.duration * 1.03 / sound.duration, 0.91, 1.10)
            try:
                sound = call(sound, "Change gender", 65, 290, 1.048, 0, 1.0, stretch)
                contour = 0.49 * _contour(sound) + 0.51 * _contour(guide)
                hz = np.clip((105 if closing else 109) * np.exp2(contour), 77, 230)
                obj = call(sound, "To Manipulation", 0.01, 65, 290)
                tier = call("Create PitchTier", "intonation", 0, sound.duration)
                for t, value in zip(np.linspace(0.001, sound.duration - 0.001, len(hz)), hz):
                    call(tier, "Add point", t, value)
                call([tier, obj], "Replace pitch tier")
                audio = call(obj, "Get resynthesis (overlap-add)").values[0].copy()
            except pm.PraatError:
                # A short unvoiced fragment may lack usable pitch periods.
                audio = _trim(base).values[0].copy()
        return audio * (0.112 / max(np.sqrt(np.mean(audio**2)), 1e-6))
