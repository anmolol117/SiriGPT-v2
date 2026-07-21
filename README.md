<div align="center">
  <img src="app/ui/siri_orb_static.png" width="96" alt="SiriGPT v2" />

  # SiriGPT v2

  **A native macOS assistant that chats like a modern LLM app *and* acts on your Mac like Siri.**

  Local-first · powered by [Ollama](https://ollama.com) ·  your data never leaves your machine.
</div>

---

https://github.com/user-attachments/assets/7c6cfadd-d55c-45dc-a2f6-981c08a0ba13

---

SiriGPT v2 is a desktop assistant for macOS. It streams chat from a local (or cloud) model, remembers
things across conversations, understands files/images/voice, searches the web, runs code and draws charts —
and, through a Siri-style action layer, actually **controls your Mac** with AppleScript (volume, Messages,
Reminders, Notes, Maps, and more). Destructive actions always ask first.

## Highlights

- 💬 **Streaming chat** with any local Ollama model; hot-swap models mid-session.
- 🧠 **Two-tier memory** — per-chat history + long-term facts recalled across conversations.
- 🎙️ **Voice in / voice out** — local Whisper dictation and Edge Neural TTS answer-summaries.
- 📎 **File & image understanding** — PDF, DOCX, XLSX, PPTX, code, images (OCR), and audio.
- 🌐 **Web & images** — grounded web search and inline image results with attribution.
- 📊 **Code + charts** — runs Python in a locked-down sandbox and renders the charts inline.
- 🦾 **Siri action layer** — 26 native macOS actions with a confirmation guard for anything destructive.
- 🎨 **Themeable** — presets or a "glass" theme extracted from any photo of your choice.
- ☁️ **Optional cloud** — opt into Ollama Cloud models; the API key is stored in your macOS Keychain.

## Tech stack

| Layer | Technology |
|---|---|
| Core | Python 3.11+ |
| Agent | LangGraph + LangChain (a ReAct agent with tools + human-in-the-loop) |
| LLM runtime | Ollama — local daemon (`localhost:11434`) + Ollama Cloud (opt-in) |
| UI | HTML / CSS / JS in **pywebview** (WebKit), `marked` for markdown |
| Backend ↔ UI | local **WebSocket** bridge (`websockets`) for token/tool streaming |
| Memory | `SqliteSaver` (threads) + `SqliteStore` (facts) + `nomic-embed-text` embeddings |
| Speech-to-text | **faster-whisper** (`base`, int8, on-device) |
| Text-to-speech | **Microsoft Edge Neural TTS** (`edge-tts`, `en-US-AriaNeural`) |
| OCR | **Apple Vision** (`VNRecognizeTextRequest`) via PyObjC — on-device, no network |
| Images | `sips` (native) + Pillow; DuckDuckGo (`ddgs`) for web image results |
| Tools protocol | LangChain `@tool` + **MCP** servers via `langchain-mcp-adapters` |
| Code sandbox | restricted subprocess via native `sandbox-exec` — **no Docker** |
| Data / charts | matplotlib · pandas · numpy (inside the sandbox) |
| Secrets | Ollama API key in the **macOS Keychain** (`security`) |
| Packaging | **Briefcase** → `.app` → `.dmg` |

## Tools the assistant can use

The model decides when to call these. They come in two families.

### Standard tools

| Category | Tools |
|---|---|
| **Memory** | `remember`, `recall` |
| **Web** | `web_search`, `image_search` *(inline results with source attribution)* |
| **Vision** *(multimodal models only)* | `describe_image`, `look_at_screen` |
| **Image editing** | `ocr` *(Apple Vision)*, `resize_image`, `convert_image`, `rotate_image`, `crop_image` |
| **Code · data · charts** | `python_sandbox` *(math, pandas, matplotlib — sandboxed, no network)* |
| **MCP servers** | Weather (`@dangahagan/weather-mcp`) · Charts (`@antv/mcp-server-chart`) |

### Siri (macOS action) tools

Every AppleScript call routes through a guard: if a script matches a **destructive keyword**
(delete, erase, shutdown, …) or sends a message, the app pops a **confirmation dialog** before running.
Nothing ever blocks on the terminal.

| Category | Tools |
|---|---|
| **App & system control** | `run_applescript`, `open_app`, `close_app`, `set_volume`, `mute`, `unmute`, `toggle_dark_mode`, `lock_screen` |
| **Info** | `battery_status`, `get_ip`, `now_playing` |
| **Create & send** | `create_reminder`, `create_note`, `send_imessage` *(confirms)*, `compose_mail` *(opens a draft, never auto-sends)* |
| **Media** | `music_playpause`, `search_music_track` |
| **Web & maps** | `open_url`, `search_google`, `search_youtube`, `maps_directions` |
| **Comms & capture** | `facetime_call`, `screenshot`, `search_photos`, `say`, `notify` |

## System requirements

- **macOS 13 (Ventura) or later**, **Apple Silicon (M-series)**. *(The `.dmg` is arm64-only.)*
- **[Ollama](https://ollama.com)** installed and running, with at least one model pulled — this is a hard requirement.
- ~**1 GB** free disk for the app; models are downloaded separately by Ollama.
- **Node.js** (optional) — only needed for the Weather/Chart MCP servers (`npx`); skipped gracefully if absent.
- **Internet** is only used for: web/image search, weather, voice-summary TTS, and cloud models.
  Core local chat, memory, OCR, dictation, and the Siri layer all work **fully offline**.

## Install & use (macOS)

### 1. Install Ollama and pull a model

```bash
# install Ollama from https://ollama.com, then:
ollama pull llama3.1:8b        # or any chat model you like
ollama pull nomic-embed-text   # optional — enables semantic long-term memory
```

### 2. Install SiriGPT v2

**From the `.dmg`** (recommended): download the latest `Siri Agent-x.y.z.dmg` from the
[Releases](../../releases) page, open it, and drag **Siri Agent** to Applications.

> The app is not notarized, so on first launch macOS may say it's from an unidentified developer.
> **Right-click the app → Open** (once), or run `xattr -dr com.apple.quarantine "/Applications/Siri Agent.app"`.

**From source** (for developers):

```bash
git clone https://github.com/<you>/SiriGPT-v2.git && cd SiriGPT-v2
python3 -m venv .venv && ./.venv/bin/pip install -e .
./.venv/bin/python -m app.main
```

### 3. First launch

1. Open **Siri Agent**. If Ollama isn't running, start it; the model picker (bottom of the chat bar)
   lists your installed models and lets you pull more.
2. Type a message and send. Switch models any time from the picker.
3. macOS will ask for permissions the first time a feature needs them — **Automation, Microphone,
   Screen Recording, Photos**. Approve them, or grant later in *System Settings → Privacy & Security*.

### Using it

- **`+` menu** — attach photos & files, toggle **Web Search**, toggle **Deep Analysis** (a research loop).
- **🎙️ mic** — dictate into the chat box (local Whisper).
- **🔊 speaker** — hear a spoken one-paragraph summary of the last answer.
- **Ask it to act** — e.g. *"set volume to 20"*, *"what's my battery?"*, *"remind me to call Sam at 5"*,
  *"text Mom I'm on my way"* (asks to confirm), *"open Safari and search for M4 benchmarks"*.
- **Sidebar** — every chat is saved; search, rename, delete, or start a new one.
- **Settings** (gear, bottom-left) — edit the **System Prompt** and **Personal Intelligence**, add an
  **Ollama Cloud** key, read the **Siri Guide**, and pick a **Theme** (including one built from your own photo).

## Privacy & your data

Everything you create lives in **`~/Library/Application Support/SiriAgent/`** on your Mac —
chat history, long-term memory, system prompt, and personal notes. It is **never** bundled into the app
and never leaves your machine unless you opt into a cloud model. The Ollama API key is stored in the
**macOS Keychain**, not in plaintext.

## Building the `.dmg` yourself

```bash
./.venv/bin/briefcase create macOS     # scaffold + bundle dependencies (one-time)
./.venv/bin/briefcase build   macOS     # build the .app
./.venv/bin/briefcase package macOS --adhoc-sign   # → dist/Siri Agent-x.y.z.dmg
```

For distribution without Gatekeeper warnings, sign + notarize with an Apple Developer ID:

```bash
./.venv/bin/briefcase package macOS --identity "Developer ID Application: Your Name (TEAMID)" --notarize
```

Packaging notes: arm64-only, min macOS 13 (an `onnxruntime` wheel constraint), **no App Sandbox**
(it would block the Siri layer), and the code sandbox re-invokes the app via `SIRI_RUN_SCRIPT` because a
Briefcase bundle has no standalone Python. In the packaged app, long-term memory falls back to
non-semantic recall (the bundled Python lacks sqlite loadable extensions).

## License

Copyright © 2026 Anmol. All rights reserved. See [LICENSE](LICENSE).
