"""Agent assembly: a prebuilt ReAct agent compiled with checkpointer + store + memory tools.
Later phases add more tools to TOOLS; the shape (build_agent per model) stays."""
from functools import lru_cache

from langgraph.prebuilt import create_react_agent

from ..tools.registry import tools_for
from .memory import get_checkpointer, get_store
from .models import chat_ollama, supports_tools
from .prompts import build_prompt


@lru_cache(maxsize=8)
def build_agent(model_name: str):
    """Cached per model — switching models is a cheap dict hit. Tools omitted for tool-less models."""
    llm = chat_ollama(model_name, temperature=0.7)
    tools = tools_for(model_name) if supports_tools(model_name) else []
    return create_react_agent(
        llm, tools,
        checkpointer=get_checkpointer(),
        store=get_store(),
        prompt=build_prompt,
    )
