"""Mic/audio → text via faster-whisper (local, transcribe-only — no spoken-conversation mode, spec §8)."""
from functools import lru_cache


@lru_cache(maxsize=1)
def _model():
    from faster_whisper import WhisperModel
    return WhisperModel("base", device="cpu", compute_type="int8")  # int8 on Apple Silicon CPU


def transcribe(path: str) -> str:
    segments, _ = _model().transcribe(path)
    return " ".join(s.text.strip() for s in segments).strip()
