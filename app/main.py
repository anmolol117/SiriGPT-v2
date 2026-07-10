import threading

import webview

from .config import UI_DIR, WS_PORT
from .server.bridge import start_in_thread
from .tools.mcp import load_mcp_tools


class Api:
    def pick_files(self):
        """Native file-open dialog → list of paths (sent to the backend for ingestion)."""
        return list(webview.windows[0].create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True) or [])


def main():
    start_in_thread()
    threading.Thread(target=load_mcp_tools, daemon=True).start()  # warm MCP tools without blocking the UI
    url = f"{(UI_DIR / 'index.html').as_uri()}?port={WS_PORT}"
    webview.create_window("Siri Agent", url=url, width=1000, height=720, min_size=(720, 560), text_select=True, js_api=Api())
    webview.start()


if __name__ == "__main__":
    main()
