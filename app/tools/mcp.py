"""Mount external MCP servers via langchain-mcp-adapters. Loaded once, defensively:
a server that fails to start (missing npx, no network, bad package) is skipped, never crashes the app."""
import asyncio
from functools import lru_cache

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

# MCP servers to mount. Weather is no-key (spec §6.1). Add servers here; each is loaded independently.
SERVERS: dict[str, dict] = {
    "weather": {"command": "npx", "args": ["-y", "@dangahagan/weather-mcp"], "transport": "stdio"},
    "chart": {"command": "npx", "args": ["-y", "@antv/mcp-server-chart"], "transport": "stdio"},
}


MCP_TIMEOUT = 15  # a slow/hanging server (e.g. npx fetching) is abandoned rather than blocking forever


def _run_async(coro):
    """Run an async coroutine from sync code, even if an event loop is already running."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        # Already inside an event loop — spin up a new one in-thread.
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()
    return asyncio.run(coro)


@lru_cache(maxsize=1)
def load_mcp_tools() -> tuple:
    """Return tools from all reachable MCP servers. Cached — the async load runs once per process.
    Safe to call repeatedly; the lru_cache ensures the heavy work happens only once."""
    tools: list = []
    for name, cfg in SERVERS.items():
        try:
            tools.extend(_sync_wrap(t) for t in _run_async(_load_one(name, cfg)))
        except Exception as e:
            print(f"[mcp] '{name}' unavailable, skipping: {e}")
    return tuple(tools)


async def _load_one(name: str, cfg: dict) -> list:
    return await asyncio.wait_for(MultiServerMCPClient({name: cfg}).get_tools(), MCP_TIMEOUT)


def _sync_wrap(t) -> StructuredTool:
    """MCP tools are async-only; the agent runs sync. Wrap so each call runs its async session inline.
    Uses a default-parameter binding to avoid the classic late-binding lambda closure bug."""
    return StructuredTool.from_function(
        func=lambda *, _t=t, **kwargs: str(_run_async(_t.ainvoke(kwargs))),
        name=t.name, description=t.description, args_schema=t.args_schema,
    )
