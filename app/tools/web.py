"""Web + image search — native DuckDuckGo (no key, no quota) behind one swappable interface (spec §6.1, §0.1)."""
import json

from langchain_core.tools import tool
from ddgs import DDGS

_TIMEOUT = 12  # seconds; abort rather than hang on slow DNS / rate-limit


@tool
def web_search(query: str, max_results: int = 5) -> str:
    """Search the web and return titles, URLs, and text snippets for the top results.
    Use this when you need to READ web content to answer a question. Unlike search_google
    (which only opens a browser tab), this tool returns the actual text you can use."""
    # ponytail: DuckDuckGo default; a Tavily/Exa/Brave swap goes here once a key lands in Settings (Phase 11).
    try:
        results = list(DDGS().text(query, max_results=max_results))
    except Exception as e:
        return f"error: {e}"
    if not results:
        return "no results"
    return "\n\n".join(f"{r['title']}\n{r['href']}\n{r['body']}" for r in results)


@tool
def image_search(query: str, max_results: int = 6) -> str:
    """Find web images to show the user. Returns image results (with source attribution) as JSON;
    the app renders them inline automatically. DO NOT output markdown image links or URLs in
    your text response. Just provide a brief conversational intro."""
    try:
        raw = list(DDGS().images(query, max_results=max_results))
    except Exception as e:
        return f"error: {e}"
    results = [{"url": r.get("image"), "thumb": r.get("thumbnail"), "source": r.get("url"),
                "title": r.get("title", "")} for r in raw if r.get("image")]
    return json.dumps(results) if results else "no images found"


WEB_TOOLS = [web_search, image_search]
