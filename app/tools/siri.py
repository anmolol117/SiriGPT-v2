"""Siri tools: the native AppleScript / macOS action layer.

Every osascript call routes through `_osa`, which checks a DESTRUCTIVE keyword list and, on a match,
raises a LangGraph `interrupt` -> the bridge shows a confirmation modal -> resume approves/denies.
Never blocks on stdin. Outward-facing actions (send iMessage) confirm explicitly regardless of keywords.
"""
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from langchain_core.tools import tool
from langgraph.types import interrupt

# Keywords that force a confirmation modal before an AppleScript runs (spec §6.4, reused from prototype).
# Matched with word-boundary regex so "format" doesn't fire on "information" and "remove" doesn't fire on "Remote".
DESTRUCTIVE = ["delete", "remove", "erase", "trash", "empty trash", "shutdown", "shut down",
               "restart", "reboot", "log out", "eject", "format", "uninstall", "wipe", "kill"]
_DESTRUCTIVE_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in DESTRUCTIVE) + r")\b", re.IGNORECASE
)


def is_destructive(script: str) -> bool:
    return bool(_DESTRUCTIVE_RE.search(script))


def _esc(s: str) -> str:
    """Escape a value for embedding inside an AppleScript double-quoted string."""
    return str(s).replace("\\", "\\\\").replace('"', '\\"')


def _run_osa(script: str) -> str:
    try:
        p = subprocess.run(["osascript", "-"], input=script, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return "error: AppleScript timed out"
    return p.stdout.strip() if p.returncode == 0 else f"error: {p.stderr.strip()}"


def _confirm(action: str, detail: str) -> bool:
    """Pause the graph for a UI yes/no. Returns True if the user approved."""
    return bool(interrupt({"action": action, "detail": detail}))


def _osa(script: str) -> str:
    if is_destructive(script) and not _confirm("Run AppleScript", script):
        return "cancelled by user"
    return _run_osa(script)


def _open(url: str) -> str:
    r = subprocess.run(["open", url], capture_output=True, text=True)
    if r.returncode != 0:
        return f"error: could not open {url}: {r.stderr.strip()}"
    return f"opened {url}"


def _app_running(name: str) -> bool:
    return _run_osa(f'tell application "System Events" to (name of processes) contains "{_esc(name)}"') == "true"


# --- Core control ---
@tool
def run_applescript(script: str) -> str:
    """Run arbitrary AppleScript on the Mac. Destructive scripts require user confirmation."""
    return _osa(script)


@tool
def open_app(name: str) -> str:
    """Open/activate a macOS app by name (e.g. 'Safari', 'Notes')."""
    return _osa(f'tell application "{_esc(name)}" to activate') or f"opened {name}"


@tool
def close_app(name: str) -> str:
    """Quit a macOS app by name."""
    return _osa(f'tell application "{_esc(name)}" to quit') or f"closed {name}"


@tool
def send_imessage(recipient: str, message: str) -> str:
    """Send an iMessage to a contact name, phone number, or email. Sends immediately after confirmation."""
    if not _confirm("Send iMessage", f"To {recipient}:\n{message}"):
        return "cancelled by user"
    return _run_osa(
        f'tell application "Messages"\n'
        f'  set svc to 1st account whose service type = iMessage\n'
        f'  send "{_esc(message)}" to participant "{_esc(recipient)}" of svc\n'
        f'end tell') or f"sent to {recipient}"


@tool
def create_reminder(title: str, notes: str = "") -> str:
    """Create a reminder in the Reminders app."""
    props = f'name:"{_esc(title)}", body:"{_esc(notes)}"'
    return _run_osa(f'tell application "Reminders" to make new reminder with properties {{{props}}}') or f"reminder: {title}"


@tool
def create_note(content: str) -> str:
    """Create a new note in the Apple Notes app. Content can be plain text or HTML."""
    return _run_osa(f'tell application "Notes" to make new note with properties {{body:"{_esc(content)}" }}') or "note created"


# --- System state ---
@tool
def set_volume(level: int) -> str:
    """Set system output volume (0-100)."""
    return _run_osa(f"set volume output volume {max(0, min(100, int(level)))}") or f"volume set to {level}"


@tool
def mute() -> str:
    """Mute system audio."""
    return _run_osa("set volume with output muted") or "muted"


@tool
def unmute() -> str:
    """Unmute system audio."""
    return _run_osa("set volume without output muted") or "unmuted"


@tool
def toggle_dark_mode() -> str:
    """Toggle macOS dark/light appearance."""
    return _run_osa('tell application "System Events" to tell appearance preferences '
                    'to set dark mode to not dark mode') or "toggled appearance"


@tool
def lock_screen() -> str:
    """Lock the screen."""
    return _run_osa('tell application "System Events" to keystroke "q" using {command down, control down}') or "locked"


@tool
def battery_status() -> str:
    """Report battery percentage and charging state."""
    out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    m = re.search(r"(\d+)%.*?;\s*([\w ]+);", out)
    return f"{m.group(1)}% ({m.group(2).strip()})" if m else out.strip() or "unknown"


@tool
def get_ip() -> str:
    """Get the Mac's current local IP address."""
    for iface in ("en0", "en1"):
        r = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return "no active network"


# --- Media (must not cold-launch apps: check the process first) ---
@tool
def now_playing() -> str:
    """What's currently playing in Music or Spotify (only if already running)."""
    for app in ("Music", "Spotify"):
        if _app_running(app):
            r = _run_osa(f'tell application "{app}" to if player state is playing '
                         f'then return (name of current track) & " — " & (artist of current track)')
            if r and not r.startswith("error"):
                return f"{app}: {r}"
    return "nothing playing"


@tool
def music_playpause() -> str:
    """Play/pause the running music app (Music or Spotify)."""
    for app in ("Music", "Spotify"):
        if _app_running(app):
            _run_osa(f'tell application "{app}" to playpause')
            return f"toggled {app}"
    return "no music app running"


@tool
def search_music_track(query: str) -> str:
    """Search the Apple Music library for tracks matching a query. Returns matching track names."""
    r = _run_osa(f'tell application "Music" to get name of tracks whose name contains "{_esc(query)}"')
    return r or "no matches"  # ponytail: library search cold-launches Music; catalog search would need MusicKit


# --- Voice & notifications ---
@tool
def say(text: str) -> str:
    """Speak text aloud using the macOS system voice. Use for short phrases the user should HEAR.
    For silent alerts, use notify() instead."""
    try:
        subprocess.run(["say", text], timeout=60)
    except subprocess.TimeoutExpired:
        return "error: speech timed out"
    return "spoke"


@tool
def notify(title: str, message: str) -> str:
    """Show a macOS notification banner (visual, no audio). Use for alerts the user should SEE.
    For speaking aloud, use say() instead."""
    return _run_osa(f'display notification "{_esc(message)}" with title "{_esc(title)}"') or "notified"


# --- Web & search ---
@tool
def open_url(url: str) -> str:
    """Open a URL in the default browser. This only opens a tab — it does NOT return page content.
    CRITICAL: DO NOT use this unless the user EXPLICITLY asks you to 'open' a website. If they ask a question or want information, use the web_search tool instead.
    Only call this ONCE per user request."""
    return _open(url)


@tool
def search_google(query: str) -> str:
    """Open a Google search in the browser. This only opens a tab — it does NOT return search results.
    CRITICAL: DO NOT use this unless the user EXPLICITLY asks you to 'open' a Google search. If they want an answer to a question, use the web_search tool instead.
    This automatically opens the browser tab. DO NOT call this multiple times, and DO NOT call open_url afterward."""
    return _open(f"https://www.google.com/search?q={quote(query)}")


@tool
def search_youtube(query: str) -> str:
    """Open a YouTube search in the browser. This only opens a tab — it does NOT return video info.
    CRITICAL: DO NOT use this unless the user EXPLICITLY asks to 'open' or 'search YouTube'.
    This automatically opens the browser tab. DO NOT call this multiple times, and DO NOT call open_url afterward."""
    return _open(f"https://www.youtube.com/results?search_query={quote(query)}")


# --- Screen ---
@tool
def screenshot(path: str = "") -> str:
    """Capture the screen to a PNG file and return its path."""
    dest = path or str(Path.home() / "Desktop" / f"siri-agent-{int(time.time())}.png")
    subprocess.run(["screencapture", "-x", dest])
    return dest


# --- Maps / Photos / Communication ---
@tool
def maps_directions(destination: str, source: str = "") -> str:
    """Open directions in Apple Maps to a destination (optionally from a source)."""
    url = f"maps://?daddr={quote(destination)}" + (f"&saddr={quote(source)}" if source else "")
    return _open(url)


@tool
def search_photos(query: str) -> str:
    """Open the Photos app (text search isn't scriptable; use the Photos search field)."""
    _run_osa('tell application "Photos" to activate')
    return f"Opened Photos — search '{query}' in the app's search field."


@tool
def facetime_call(target: str) -> str:
    """Start a FaceTime call to a phone number or email."""
    return _open(f"facetime://{quote(target)}")


@tool
def compose_mail(to: str, subject: str = "", body: str = "", cc: str = "", bcc: str = "") -> str:
    """Open a pre-filled email draft (does NOT send)."""
    params = urlencode({k: v for k, v in (("subject", subject), ("body", body), ("cc", cc), ("bcc", bcc)) if v})
    return _open(f"mailto:{to}" + (f"?{params}" if params else ""))


SIRI_TOOLS = [
    run_applescript, open_app, close_app, send_imessage, create_reminder, create_note,
    set_volume, mute, unmute, toggle_dark_mode, lock_screen, battery_status, get_ip,
    now_playing, music_playpause, search_music_track,
    say, notify,
    open_url, search_google, search_youtube,
    screenshot, maps_directions, search_photos, facetime_call, compose_mail,
]
