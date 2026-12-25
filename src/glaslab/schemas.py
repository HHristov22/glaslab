import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .voices import LOOKUP


class Speech(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)
    voice: str
    text: str = Field(min_length=1, max_length=4000)
    format: Literal["mp3", "wav", "opus", "pcm"] = "mp3"
    speed: float = Field(default=1, ge=0.5, le=2)
    pitch: float = Field(default=0, ge=-6, le=6)
    volume_db: float = Field(default=0, ge=-20, le=6)
    sentence_pause_ms: int = Field(default=0, ge=0, le=2000)
    paragraph_pause_ms: int = Field(default=0, ge=0, le=4000)

    pronunciations: dict[str, str] = Field(default_factory=dict, max_length=64)

    @model_validator(mode="after")
    def substitute(self):
        if self.pronunciations:
            if any(
                not k or not v or len(k) > 80 or len(v) > 100
                for k, v in self.pronunciations.items()
            ):
                raise ValueError("dictionary")
            words = "|".join(
                re.escape(k) for k in sorted(self.pronunciations, key=len, reverse=True)
            )
            expanded = re.sub(
                r"(?<!\w)(?:" + words + r")(?!\w)", lambda m: self.pronunciations[m[0]], self.text
            )
            if len(expanded) > 4000:
                raise ValueError("length")
            self.text = self.plain(expanded)
        return self

    @field_validator("voice")
    @classmethod
    def allowed(cls, value):
        if value not in LOOKUP:
            raise ValueError("voice")
        return value

    @field_validator("text")
    @classmethod
    def plain(cls, value):
        value = unicodedata.normalize("NFC", value)
        if (
            any(c in value for c in "[]")
            or not re.search(r"[а-яА-Я0-9]", value)
            and not re.search(r"[a-zA-Z]", value)
            or re.search(r"\S{101}", value)
        ):
            raise ValueError("text")
        return value


class VoiceInfo(BaseModel):
    id: str
    name: str
    gender: Literal["male", "female"]
    language: Literal["bg"]
    sample: str


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[Speech] = Field(min_length=1, max_length=8)


class AudioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: Literal["glaslab", "tts-1", "tts-1-hd", "gpt-4o-mini-tts"]
    input: str
    voice: str
    response_format: Literal["mp3", "pcm", "opus", "wav"] = "mp3"
    speed: float = 1
