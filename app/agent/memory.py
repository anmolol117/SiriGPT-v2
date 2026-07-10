"""Memory: short-term checkpointer (per-thread), long-term store (facts), and thread listing.

Two systems, kept separate (spec §7):
  - SqliteSaver  → full chat state per thread_id, auto-persisted.
  - SqliteStore  → facts learned across chats, single-user namespace, optional semantic index.
Personal Intelligence (user-authored) is handled in prompts.py, not here.
"""
import sqlite3
import uuid
import threading

from langchain_core.tools import tool
from langchain_ollama import OllamaEmbeddings
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore

from ..config import CHECKPOINTS_DB, MEMORY_DB
from .models import list_models

NAMESPACE = ("memory",)  # constant — one user per install (spec §0 #9), never keyed by thread_id.

_local = threading.local()
_semantic = False


def _conn(path) -> sqlite3.Connection:
    # isolation_level=None: the store issues its own BEGIN.
    c = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")  # allow concurrent readers and writers
    return c


def get_checkpointer() -> SqliteSaver:
    if not hasattr(_local, "saver"):
        _local.saver = SqliteSaver(_conn(CHECKPOINTS_DB))
        _local.saver.setup()
    return _local.saver


def get_store() -> SqliteStore:
    global _semantic
    if not hasattr(_local, "store"):
        # Semantic index needs sqlite loadable extensions (sqlite-vec). The packaged app's bundled
        # Python is built without them, so fall back to a non-semantic store there (recall returns
        # recent facts). Requires the embeddings model too (spec: the index is optional).
        index = None
        if (hasattr(sqlite3.Connection, "enable_load_extension")
                and any(m.startswith("nomic-embed-text") for m in list_models())):
            index = {"dims": 768, "embed": OllamaEmbeddings(model="nomic-embed-text"), "fields": ["text"]}
            _semantic = True
        _local.store = SqliteStore(_conn(MEMORY_DB), index=index)
        _local.store.setup()
    return _local.store


def remember_fact(text: str) -> None:
    get_store().put(NAMESPACE, str(uuid.uuid4()), {"text": text})


def recall_facts(query: str, k: int = 5) -> list[str]:
    store = get_store()
    try:
        items = store.search(NAMESPACE, query=query, limit=k) if _semantic else store.search(NAMESPACE, limit=k)
    except Exception:
        items = store.search(NAMESPACE, limit=k)  # ponytail: no-index fallback returns recent facts, not ranked
    return [it.value.get("text", "") for it in items if it.value.get("text")]


# --- tools bound to the agent (model-driven writes; recall is also auto-injected via prompts.py) ---
@tool
def remember(fact: str) -> str:
    """Save a durable fact about the user (preferences, names, context) for future conversations."""
    remember_fact(fact)
    return "saved"


@tool
def recall(query: str) -> str:
    """Search long-term memory for facts relevant to the query."""
    hits = recall_facts(query)
    return "\n".join(hits) if hits else "(nothing found)"


# --- thread listing/loading for the sidebar (derived from the checkpointer; no extra table) ---
def _messages(checkpoint) -> list:
    return checkpoint.get("channel_values", {}).get("messages", []) if checkpoint else []


def list_threads() -> list[dict]:
    saver = get_checkpointer()
    conn = _conn(CHECKPOINTS_DB)
    conn.execute("CREATE TABLE IF NOT EXISTS thread_titles (thread_id TEXT PRIMARY KEY, title TEXT)")
    titles = dict(conn.execute("SELECT thread_id, title FROM thread_titles").fetchall())
    
    seen: dict[str, str] = {}
    for ct in saver.list(None):  # newest-first across all threads
        tid = ct.config["configurable"]["thread_id"]
        if tid in seen:
            continue
        if tid in titles:
            title = titles[tid]
        else:
            title = next((m.content[:60].strip() for m in _messages(ct.checkpoint)
                          if getattr(m, "type", None) == "human" and m.content), "New chat")
        seen[tid] = title
    return [{"thread_id": t, "title": title} for t, title in seen.items()]


def set_thread_title(thread_id: str, title: str) -> None:
    conn = _conn(CHECKPOINTS_DB)
    conn.execute("CREATE TABLE IF NOT EXISTS thread_titles (thread_id TEXT PRIMARY KEY, title TEXT)")
    conn.execute("INSERT OR REPLACE INTO thread_titles (thread_id, title) VALUES (?, ?)", (thread_id, title))


def delete_thread(thread_id: str) -> None:
    conn = _conn(CHECKPOINTS_DB)
    conn.execute("DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,))
    conn.execute("DELETE FROM checkpoints_writes WHERE thread_id = ?", (thread_id,))
    conn.execute("DELETE FROM thread_titles WHERE thread_id = ?", (thread_id,))


def clear_all_threads() -> None:
    conn = _conn(CHECKPOINTS_DB)
    conn.execute("DELETE FROM checkpoints")
    conn.execute("DELETE FROM checkpoints_writes")
    conn.execute("DELETE FROM thread_titles")


def get_raw_messages(thread_id: str) -> list:
    ct = get_checkpointer().get_tuple({"configurable": {"thread_id": thread_id}})
    return _messages(ct.checkpoint if ct else None)


def thread_messages(thread_id: str) -> list[dict]:
    role = {"human": "user", "ai": "assistant"}
    return [{"role": role[m.type], "content": m.content}
            for m in get_raw_messages(thread_id)
            if getattr(m, "type", None) in role and getattr(m, "content", "")]
