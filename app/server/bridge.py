"""WebSocket bridge between the pywebview UI and the agent. One blocking thread per connection."""
import base64
import json
import tempfile
import threading
import uuid
from pathlib import Path

from langchain_core.messages import AIMessageChunk, HumanMessage
from langgraph.types import Command
from websockets.sync.server import serve

from ..agent.graph import build_agent
from ..agent.memory import list_threads, thread_messages, get_raw_messages, delete_thread, clear_all_threads
from ..agent.models import (CLOUD_MODELS, clear_api_key, cloud_enabled, list_chat_models,
                            ollama_up, pull_model, set_api_key)
from ..agent.modes import DEFAULT_RECURSION, apply_modes
from ..config import PERSONAL_INTEL_FILE, SYSTEM_PROMPT_FILE, WS_PORT
from ..io.files import ingest


def _config(thread_id: str, recursion_limit: int = DEFAULT_RECURSION) -> dict:
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit}


def _models_msg() -> str:
    return json.dumps({"type": "models", "models": list_chat_models(), "ollama_up": ollama_up(),
                       "cloud_models": CLOUD_MODELS, "cloud_enabled": cloud_enabled()})


def _stream(ws, agent, inp, config):
    """Stream one agent run. Emits tool-step progress and pauses on a destructive-action interrupt.
    Stays sync (sync checkpointer + thread listing); MCP tools are sync-wrapped in tools/mcp.py."""
    for mode, chunk in agent.stream(inp, config=config, stream_mode=["messages", "updates"]):
        if mode == "messages":
            msg, _meta = chunk
            if isinstance(msg, AIMessageChunk) and msg.content:
                ws.send(json.dumps({"type": "token", "content": msg.content}))
        elif mode == "updates" and isinstance(chunk, dict):
            if "__interrupt__" in chunk:
                ws.send(json.dumps({"type": "confirm", "request": chunk["__interrupt__"][0].value}))
                return  # wait for the UI to send a `resume`
            for update in chunk.values():
                for m in (update or {}).get("messages", []):
                    for call in getattr(m, "tool_calls", None) or []:  # visible progress
                        ws.send(json.dumps({"type": "step", "label": f"Using {call['name']}"}))
                    if getattr(m, "type", None) == "tool":  # renderable results (images / charts)
                        _emit_output(ws, m)
    ws.send(json.dumps({"type": "done"}))


def _emit_output(ws, tool_msg):
    name = getattr(tool_msg, "name", "")
    content = tool_msg.content if isinstance(tool_msg.content, str) else str(tool_msg.content)
    if name == "image_search":
        try:
            results = json.loads(content)
        except (ValueError, TypeError):
            results = []
        if results:
            ws.send(json.dumps({"type": "images", "results": results}))
    for line in content.splitlines():  # sandbox emits "[chart] <path>"
        if line.startswith("[chart] "):
            data = _image_data_uri(line[len("[chart] "):].strip())
            if data:
                ws.send(json.dumps({"type": "chart", "data": data}))


def _image_data_uri(path: str) -> str | None:
    p = Path(path)
    if not p.is_file():
        return None
    mime = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".svg": "svg+xml"}.get(p.suffix.lower(), "png")
    return f"data:image/{mime};base64," + base64.b64encode(p.read_bytes()).decode()


def _reconstruct_history(tid: str) -> list[dict]:
    messages = []
    for m in get_raw_messages(tid):
        if getattr(m, "type", None) in ("human", "ai") and getattr(m, "content", ""):
            messages.append({"role": "user" if m.type == "human" else "assistant", "content": m.content})
        elif getattr(m, "type", None) == "tool":
            name = getattr(m, "name", "")
            content = m.content if isinstance(m.content, str) else str(m.content)
            if name == "image_search":
                try:
                    res = json.loads(content)
                    if res: messages.append({"type": "images", "results": res})
                except Exception:
                    pass
            for line in content.splitlines():
                if line.startswith("[chart] "):
                    data = _image_data_uri(line[len("[chart] "):].strip())
                    if data: messages.append({"type": "chart", "data": data})
    return messages


def _generate_title(tid: str, content: str, model: str, ws):
    try:
        from ..agent.models import chat_ollama
        from langchain_core.messages import SystemMessage, HumanMessage
        from ..agent.memory import set_thread_title, list_threads
        llm = chat_ollama(model, temperature=0.3)
        res = llm.invoke([
            SystemMessage(content="Generate a concise, 2-4 word title for a chat starting with this message. Output ONLY the title, no quotes or labels."),
            HumanMessage(content=content)
        ])
        title = res.content.strip(' "\'')
        set_thread_title(tid, title)
        ws.send(json.dumps({"type": "threads", "threads": list_threads()}))
    except Exception as e:
        print(f"Title generation failed: {e}")


def _handle(ws):
    for raw in ws:
        try:
            msg = json.loads(raw)
            match msg.get("type"):
                case "list_models":
                    ws.send(_models_msg())
                case "set_api_key":
                    set_api_key(msg["key"]) if msg.get("key") else clear_api_key()
                    build_agent.cache_clear()  # rebuild cloud agents with the new key
                    ws.send(_models_msg())
                case "get_settings":
                    from ..agent.prompts import BASE
                    ws.send(json.dumps({"type": "settings",
                                        "system_prompt": SYSTEM_PROMPT_FILE.read_text() or BASE,
                                        "personal_intelligence": PERSONAL_INTEL_FILE.read_text(),
                                        "cloud_enabled": cloud_enabled()}))
                case "save_settings":
                    SYSTEM_PROMPT_FILE.write_text(msg.get("system_prompt", ""))
                    PERSONAL_INTEL_FILE.write_text(msg.get("personal_intelligence", ""))
                    ws.send(json.dumps({"type": "settings_saved"}))
                case "list_threads":
                    ws.send(json.dumps({"type": "threads", "threads": list_threads()}))
                case "load_thread":
                    tid = msg["thread_id"]
                    ws.send(json.dumps({"type": "thread", "thread_id": tid, "messages": _reconstruct_history(tid)}))
                case "delete_thread":
                    delete_thread(msg["thread_id"])
                    ws.send(json.dumps({"type": "threads", "threads": list_threads()}))
                case "clear_all_threads":
                    clear_all_threads()
                    ws.send(json.dumps({"type": "threads", "threads": list_threads()}))
                case "pull":
                    for ev in pull_model(msg["model"]):
                        ws.send(json.dumps({"type": "pull_progress", **ev}))
                    ws.send(_models_msg())
                case "transcribe":
                    from ..io.stt import transcribe
                    audio = Path(tempfile.mktemp(suffix=f".{msg.get('ext', 'webm')}"))
                    audio.write_bytes(base64.b64decode(msg["audio"]))
                    ws.send(json.dumps({"type": "transcript", "text": transcribe(str(audio))}))
                case "voice_summary":
                    from ..io.tts import summarize_and_speak
                    ws.send(json.dumps({"type": "audio", "data": summarize_and_speak(msg["model"], msg["text"])}))
                case "chat":
                    is_new = not msg.get("thread_id")
                    tid = msg.get("thread_id") or str(uuid.uuid4())
                    ws.send(json.dumps({"type": "thread_id", "thread_id": tid}))  # UI adopts new-chat ids
                    content = msg["content"]
                    if is_new:
                        threading.Thread(target=_generate_title, args=(tid, content, msg["model"], ws), daemon=True).start()
                    for path in msg.get("attachments", []):  # extracted file context is appended to the turn
                        content += f"\n\n--- Attached file: {Path(path).name} (path: {path}) ---\n{ingest(path)}"
                    content, limit = apply_modes(content, msg.get("web_search"), msg.get("deep_analysis"))
                    # Only the new turn is sent; the checkpointer restores prior history for this thread.
                    _stream(ws, build_agent(msg["model"]), {"messages": [HumanMessage(content)]}, _config(tid, limit))
                case "resume":
                    # User answered a confirmation modal; continue the paused run.
                    _stream(ws, build_agent(msg["model"]), Command(resume=bool(msg["approved"])), _config(msg["thread_id"]))
        except Exception as e:  # keep the socket alive; surface the error to the UI
            ws.send(json.dumps({"type": "error", "message": str(e)}))


def start_in_thread():
    def run():
        with serve(_handle, "127.0.0.1", WS_PORT) as server:
            server.serve_forever()

    threading.Thread(target=run, daemon=True).start()
