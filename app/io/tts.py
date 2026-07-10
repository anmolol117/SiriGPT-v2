"""Voice-summary (spec §10): last assistant message → one-paragraph LLM summary → Edge Neural TTS → audio."""
import asyncio
import base64
import tempfile
from pathlib import Path

VOICE = "en-US-AriaNeural"  # Microsoft Edge Neural TTS (free, high quality)


def summarize_and_speak(model: str, text: str) -> str:
    """Return a `data:audio/mp3;base64,...` URI of a spoken one-paragraph summary of `text`."""
    return _speak(_summarize(model, text))


def _summarize(model: str, text: str) -> str:
    from ..agent.models import chat_ollama
    prompt = ("Summarize the following in one clear, natural paragraph suitable for reading aloud. "
              "Output only the summary, no preamble.\n\n" + text)
    return chat_ollama(model, temperature=0.3).invoke(prompt).content.strip()


def _speak(text: str) -> str:
    import edge_tts
    path = Path(tempfile.mktemp(suffix=".mp3"))
    asyncio.run(edge_tts.Communicate(text, VOICE).save(str(path)))
    return "data:audio/mp3;base64," + base64.b64encode(path.read_bytes()).decode()
