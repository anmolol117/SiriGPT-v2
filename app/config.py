from pathlib import Path

# All persistent data lives here — NEVER inside the .app bundle (spec §0.2).
APP_SUPPORT = Path.home() / "Library" / "Application Support" / "SiriAgent"
APP_SUPPORT.mkdir(parents=True, exist_ok=True)

UI_DIR = Path(__file__).parent / "ui"

# Persistent stores + settings files (spec §7, §11). Created empty so Settings can edit them later.
CHECKPOINTS_DB = APP_SUPPORT / "checkpoints.db"   # short-term: one thread per chat
MEMORY_DB = APP_SUPPORT / "memory.db"             # long-term: facts learned across chats
SYSTEM_PROMPT_FILE = APP_SUPPORT / "system_prompt.md"
PERSONAL_INTEL_FILE = APP_SUPPORT / "personal_intelligence.md"
for _f in (SYSTEM_PROMPT_FILE, PERSONAL_INTEL_FILE):
    _f.touch(exist_ok=True)

# ponytail: fixed loopback port for the single-user desktop bridge.
# If it ever collides, bind port 0 and inject the chosen port into the UI URL (already read from ?port=).
WS_PORT = 52411
