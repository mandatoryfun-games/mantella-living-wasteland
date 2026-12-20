"""Anthropic prompt caching through OpenRouter.

The system prompt is ~7k tokens and goes out with every turn, 1.5 times a
minute in a lively conversation; that can be ~730k input tokens an hour. Almost all of it is identical from
turn to turn - bios, rules, world facts - and Anthropic will serve a repeat
prefix from cache at a tenth of the price (a write costs 1.25x, five-minute
TTL). OpenRouter passes the marker through as `cache_control` on a text
block; at most four breakpoints, and the cached prefix must clear the
model's minimum (1,024 tokens on Sonnet, 4,096 on Haiku 4.5 - the prompt
does).

Two breakpoints: the system prompt, and the most recent user turn before
the current one, so the history is cached incrementally as it grows. Only
Anthropic models on OpenRouter are touched; anything else goes out exactly
as built. The message dicts handed in are never mutated.
"""
from typing import Any

EPHEMERAL = {"type": "ephemeral"}


def wants_cache_control(model: str | None, base_url: str | None) -> bool:
    return bool(model) and bool(base_url) and "openrouter" in base_url and model.startswith("anthropic/")


def _marked(content: Any) -> Any:
    """The content as a block list with the marker on its last text block."""
    if isinstance(content, str):
        if not content:
            return content
        return [{"type": "text", "text": content, "cache_control": dict(EPHEMERAL)}]
    if isinstance(content, list):
        blocks = [dict(b) if isinstance(b, dict) else b for b in content]
        for b in reversed(blocks):
            if isinstance(b, dict) and b.get("type") == "text":
                b["cache_control"] = dict(EPHEMERAL)
                break
        return blocks
    return content


def apply_cache_control(messages: list[dict], model: str | None, base_url: str | None) -> list[dict]:
    if not wants_cache_control(model, base_url) or not messages:
        return messages
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") == "system":
            m["content"] = _marked(m.get("content"))
    user_turns = [i for i, m in enumerate(out) if m.get("role") == "user"]
    if len(user_turns) >= 2:
        prior = out[user_turns[-2]]
        if not prior.get("tool_calls"):
            prior["content"] = _marked(prior.get("content"))
    return out


def _get(obj: Any, name: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def describe_cache_usage(usage: Any) -> str | None:
    """One log line from a response's usage, or None when it says nothing
    about caching. Works on the SDK object and on a plain dict."""
    prompt = _get(usage, "prompt_tokens")
    details = _get(usage, "prompt_tokens_details")
    if prompt is None or details is None:
        return None
    read = _get(details, "cached_tokens") or 0
    written = _get(details, "cache_write_tokens") or 0
    if not read and not written:
        return f"Input {prompt} tokens, none from cache"
    return f"Input {prompt} tokens: {read} read from cache, {written} written to it"
