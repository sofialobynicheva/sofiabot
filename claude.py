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


def ask(system, messages, json_schema=None, reference="", live=""):
    """
    Send one request to Claude and return the text of its reply.

    system      - the instructions (system prompt)
    messages    - the conversation: [{"role": "user", "content": "..."}, ...]
    json_schema - optional; if given, Claude must reply with JSON in this shape
    reference   - optional big, rarely-changing text (your context files).
                  It's marked for prompt caching: if the same text is sent
                  again within a few minutes (e.g. several chat messages in
                  a row), the API re-uses it at about a tenth of the price.
    live        - optional text that changes every time (today's plan, the
                  calendar). It goes after the cached part so it doesn't
                  break the cache.

    Raises an error if there's no API key, the call fails, or Claude stops
    early. Callers decide what to do then (the planner falls back, chat
    says sorry).
    """
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("no ANTHROPIC_API_KEY in .env")

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    # The system prompt is sent as blocks, in this order: instructions,
    # reference (cached up to and including this block), live.
    system_blocks = [{"type": "text", "text": system}]
    if reference:
        system_blocks.append({
            "type": "text",
            "text": "Her reference files (data/context/):\n\n" + reference,
            "cache_control": {"type": "ephemeral"},
        })
    if live:
        system_blocks.append({"type": "text", "text": live})

    request = {
        "model": config.CLAUDE_MODEL,
        "max_tokens": 16000,
        "system": system_blocks,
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
