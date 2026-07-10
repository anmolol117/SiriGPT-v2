"""Per-turn request modes (spec §9): Web Search and Deep Analysis. Each modifies only the current turn.

Directives are prefixed to the user's message (ephemeral to that turn) and tunable here. Deep Analysis
also raises the agent's recursion limit so the research loop has room to iterate.
"""
DEFAULT_RECURSION = 40
DEEP_RECURSION = 120

WEB_SEARCH_DIRECTIVE = (
    "For this request, use the web_search tool to ground your answer in current information before "
    "responding, and cite the source URLs you relied on."
)

DEEP_ANALYSIS_DIRECTIVE = (
    "Approach this as a deep research task. Work in a loop until the answer is high-quality and well-supported:\n"
    "1. Decompose the question into what you need to find out.\n"
    "2. Use tools (web_search, python_sandbox, and others) to gather evidence — search more than once if useful.\n"
    "3. Evaluate what you found; find gaps or contradictions and resolve them with further tool calls.\n"
    "4. Iterate until the result is thorough and grounded, then synthesize a clear answer citing sources."
)


def apply_modes(content: str, web_search: bool = False, deep_analysis: bool = False) -> tuple[str, int]:
    """Return the (possibly directive-prefixed) turn content and the recursion limit to use for it."""
    directives = []
    if web_search:
        directives.append(WEB_SEARCH_DIRECTIVE)
    if deep_analysis:
        directives.append(DEEP_ANALYSIS_DIRECTIVE)
    text = "\n\n".join([*directives, content]) if directives else content
    return text, (DEEP_RECURSION if deep_analysis else DEFAULT_RECURSION)
