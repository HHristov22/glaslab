"""Bulgarian text to speech, with no server required."""

from .client import GlasLab

__all__ = ["GlasLab", "download", "generate", "speak", "voices"]

_default = GlasLab()
voices = GlasLab.voices
speak = _default.speak
generate = _default.generate
download = _default.download
