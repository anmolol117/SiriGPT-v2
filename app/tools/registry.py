"""Single place that assembles every tool bound to the agent. Later phases append their tool groups here."""
from ..agent.memory import recall, remember
from ..agent.models import is_vision
from .image import IMAGE_TOOLS, make_vision_tools
from .mcp import load_mcp_tools
from .sandbox import SANDBOX_TOOLS
from .siri import SIRI_TOOLS
from .web import WEB_TOOLS


def all_tools() -> list:
    """Model-agnostic tools, always available. MCP tools are loaded defensively and cached
    (skipped if unreachable on first load; subsequent calls return the cached tuple instantly)."""
    return [remember, recall, *SIRI_TOOLS, *IMAGE_TOOLS, *WEB_TOOLS, *SANDBOX_TOOLS, *load_mcp_tools()]


def tools_for(model: str) -> list:
    """Tools for a specific model — adds vision understanding only on multimodal models."""
    return all_tools() + (make_vision_tools(model) if is_vision(model) else [])
