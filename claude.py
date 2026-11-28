"""
claude.py: the one place that calls the Claude API.

The planner, the #chat replies and the chat summary all go through ask(),
so the API key check, the model choice and the error handling live here
instead of being copied three times.
"""

import anthropic

import config

# Models that accept the API's built-in "refusal fallback": if the model
# declines a request, the API retries it on another model automatically.
# Other models don't accept the setting, so it's only sent for these.
MODELS_WITH_FALLBACK = {
    "claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5",
    "claude-fable-5-1", "claude-fable-5-2",
}


def ask(system, messages, json_schema=None):
    """
    Send one request to Claude and return the text of its reply.

    system      - the instructions (system prompt)
    messages    - the conversation: [{"role": "user", "content": "..."}, ...]
    json_schema - optional; if given, Claude must reply with JSON in this shape

    Raises an error if there's no API key, the call fails, or Claude stops
    early. Callers decide what to do then (the planner falls back, chat
    says sorry).
    """
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("no ANTHROPIC_API_KEY in .env")

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    request = {
        "model": config.CLAUDE_MODEL,
        "max_tokens": 16000,
        "system": system,
        "messages": messages,
    }
    if json_schema:
        request["output_config"] = {"format": {"type": "json_schema", "schema": json_schema}}
    if config.CLAUDE_MODEL in MODELS_WITH_FALLBACK:
        request["betas"] = ["server-side-fallback-2026-07-01"]
        request["fallbacks"] = "default"

    response = client.beta.messages.create(**request)

    if response.stop_reason != "end_turn":
        # e.g. "max_tokens" (cut off) or "refusal" (declined)
        raise RuntimeError(f"Claude stopped early: {response.stop_reason}")
    return next(block.text for block in response.content if block.type == "text")
