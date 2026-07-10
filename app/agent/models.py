"""Ollama model layer: detect, list, pull, and Ollama Cloud (opt-in, API key in macOS Keychain)."""
import subprocess
from functools import lru_cache

import ollama
from langchain_ollama import ChatOllama

# --- Ollama Cloud (opt-in) ---
CLOUD_HOST = "https://ollama.com"
# Curated cloud catalog (the `-cloud`-tagged models). One account/API key covers these (spec §5).
# ponytail: static list — verify against the live catalog at build time; a signed-in daemon also serves these.
CLOUD_MODELS = [
    "qwen3-coder-next-cloud",
    "deepseek-v3.2-cloud",
    "gpt-oss:20b-cloud",
    "minimax-m2.5-cloud",
    "ministral-3:3b-cloud",
    "gemini-3-flash-preview-cloud",
    "deepseek-v3.1:671b-cloud",
    "devstral-small-2:24b-cloud",
    "gemma3:12b-cloud",
    "gemma3:27b-cloud",
    "gemma4:31b-cloud",
    "nemotron-3-super-cloud",
    "kimi-k2.7-code-cloud",
    "qwen3-coder:480b-cloud",
    "gpt-oss:120b-cloud",
    "minimax-m3-cloud",
    "gemma3:4b-cloud",
    "glm-4.7-cloud",
    "glm-5.2-cloud",
    "kimi-k2.5-cloud",
    "deepseek-v4-flash-cloud",
    "devstral-2:123b-cloud",
    "deepseek-v4-pro-cloud",
    "minimax-m2.7-cloud",
    "ministral-3:14b-cloud",
    "glm-5-cloud",
    "nemotron-3-nano:30b-cloud",
    "ministral-3:8b-cloud",
    "mistral-large-3:675b-cloud",
    "nemotron-3-ultra-cloud",
    "kimi-k2.6-cloud",
    "minimax-m2.1-cloud",
    "qwen3.5:397b-cloud"
]

_KEYCHAIN_SERVICE = "SiriAgent-OllamaKey"
_KEYCHAIN_ACCOUNT = "ollama-api-key"


def is_cloud_model(name: str) -> bool:
    return name.endswith("-cloud")


def get_api_key() -> str:
    r = subprocess.run(["security", "find-generic-password", "-a", _KEYCHAIN_ACCOUNT,
                        "-s", _KEYCHAIN_SERVICE, "-w"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def set_api_key(key: str) -> None:
    subprocess.run(["security", "add-generic-password", "-U", "-a", _KEYCHAIN_ACCOUNT,
                    "-s", _KEYCHAIN_SERVICE, "-w", key], capture_output=True)


def clear_api_key() -> None:
    subprocess.run(["security", "delete-generic-password", "-a", _KEYCHAIN_ACCOUNT,
                    "-s", _KEYCHAIN_SERVICE], capture_output=True)


def cloud_enabled() -> bool:
    """Cloud is usable once an API key is stored (a locally signed-in daemon is an alternative path)."""
    return bool(get_api_key())


def chat_ollama(model_name: str, **kwargs) -> ChatOllama:
    """Build a ChatOllama for local or cloud models. Cloud routes to ollama.com with the API key."""
    if is_cloud_model(model_name):
        real_model = model_name.removesuffix("-cloud")
        return ChatOllama(model=real_model, base_url=CLOUD_HOST,
                          client_kwargs={"headers": {"Authorization": f"Bearer {get_api_key()}"}}, **kwargs)
    return ChatOllama(model=model_name, **kwargs)


def _name(m) -> str | None:
    # ollama client versions return either objects (.model) or dicts ({"name"|"model"}).
    return getattr(m, "model", None) or (m.get("model") or m.get("name") if isinstance(m, dict) else None)


def ollama_up() -> bool:
    try:
        ollama.list()
        return True
    except Exception:
        return False


def list_models() -> list[str]:
    try:
        resp = ollama.list()
        models = getattr(resp, "models", None) or (resp.get("models", []) if isinstance(resp, dict) else [])
        return [n for m in models if (n := _name(m))]
    except Exception:
        return []


@lru_cache(maxsize=64)
def _capabilities(name: str) -> tuple[str, ...]:
    try:
        info = ollama.show(name)
        caps = getattr(info, "capabilities", None) or (info.get("capabilities") if isinstance(info, dict) else [])
        return tuple(caps or ())
    except Exception:
        return ()


def supports_tools(name: str) -> bool:
    """True if the model can do tool-calling. Gates memory tools so tool-less models (e.g. gemma) don't 400."""
    if is_cloud_model(name):
        return True  # ponytail: cloud flagship models support tools; skip the (local-only) capability probe
    return "tools" in _capabilities(name)


def is_vision(name: str) -> bool:
    """True if the model is multimodal. Gates image-understanding tools (spec §6.2)."""
    if is_cloud_model(name):
        return False  # ponytail: assume text-only for cloud; add a per-model vision flag if a cloud VLM is added
    return "vision" in _capabilities(name)


def list_chat_models() -> list[str]:
    """Picker list: chat models only. Excludes embedding-only models (e.g. nomic-embed-text)."""
    return [m for m in list_models()
            if "embedding" not in (c := _capabilities(m)) or "completion" in c]


def pull_model(name: str):
    """Yield {status, completed, total} progress events while pulling `name` (spec §5)."""
    try:
        for p in ollama.pull(name, stream=True):
            get = (lambda k: getattr(p, k, None)) if not isinstance(p, dict) else p.get
            yield {"status": get("status") or "", "completed": get("completed") or 0, "total": get("total") or 0}
    except Exception as e:
        yield {"status": f"error: {e}", "completed": 0, "total": 0}
