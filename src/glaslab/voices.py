from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    model: str
    speaker: str
    gender: Literal["male", "female"]

    melody: float = 1.0
    tempo: float = 1.0
    lift: float = 0.0
    guide: str | None = None

    @property
    def models(self):
        return (self.model, LOOKUP[self.guide].model) if self.guide else (self.model,)


VOICES = (
    Voice("yavor", "Явор", "bgmtts3", "man3", "male"),
    Voice("niki", "Ники", "bgmtts", "man", "male", tempo=1.01, lift=1.15),
    Voice("ivo", "Иво", "bgmtts2", "man", "male", tempo=1.03, guide="niki"),
    Voice("lora", "Лора", "bgmtts", "woman", "female", tempo=1.06, lift=1.0),
    Voice("vera", "Вера", "bgmtts3", "woman2", "female", melody=1.38, tempo=0.98),
    Voice("siyana", "Сияна", "bgmtts3_fast", "woman3", "female"),
)
LOOKUP = {v.id: v for v in VOICES}
MODEL_NAMES = tuple(dict.fromkeys(model for voice in VOICES for model in voice.models))
