"""Suppress in-game events that repeat for minutes on end.

filter_ingame_events collapses duplicates within a single batch, but the noisiest
events repeat ACROSS batches: a radstorm reports radiation damage on every poll,
and sitting down reports the chair again and again. Each arrival reads as fresh
news, so the NPC remarks on it again - which is what makes them sound like they
are narrating the player rather than talking to them.

An event is reported once, then held quiet for a cooldown. Fidgety, low-meaning
events get a longer one than genuine news.
"""
from __future__ import annotations

import re
import threading
import time

# Most events: worth hearing again after a couple of minutes.
COOLDOWN_DEFAULT = 120.0

# (matcher, cooldown, grouping key). The key collapses variants that mean the same
# thing - sitting down and standing up from the same chair is one fidget, not two
# events worth a remark each.
_RULES: list[tuple[re.Pattern, float, str]] = [
    (re.compile(r"radiation exposure|took damage from radiation", re.I), 600.0, "rads"),
    (re.compile(r"(rested on / used|stood up from) a\(n\)\s*(.+?)\.?$", re.I), 300.0, "furniture:{1}"),
    (re.compile(r"is Sneaking|stopped Sneaking", re.I), 300.0, "sneak"),
]

# Every distinct event text becomes a key and is never removed, so a long session -
# many locations, many NPC names - would leak slowly. Prune the oldest when it grows.
MAX_TRACKED = 512

_last_seen: dict[str, float] = {}
# Written from HTTP handler threads. Without this, _prune's sort raised
# "dictionary changed size during iteration" whenever another request
# recorded an event mid-sort.
_lock = threading.Lock()


def _prune() -> None:
    if len(_last_seen) <= MAX_TRACKED:
        return
    for key in sorted(_last_seen, key=_last_seen.get)[:len(_last_seen) - MAX_TRACKED]:
        _last_seen.pop(key, None)


def reset_event_cooldowns() -> None:
    with _lock:
        _last_seen.clear()


def _classify(text: str) -> tuple[str, float]:
    for pattern, cooldown, key in _RULES:
        m = pattern.search(text)
        if m:
            if "{1}" in key:
                try:
                    key = key.replace("{1}", (m.group(2) or "").strip().lower())
                except IndexError:
                    key = key.replace("{1}", "")
            return key, cooldown
    return text.strip().lower(), COOLDOWN_DEFAULT


def should_report(event: str, now: float | None = None,
                  cooldown: float | None = None) -> bool:
    """True the first time an event is seen, and again once its cooldown expires.

    `cooldown` overrides the rule table. Callers that have already worked out
    their own key - combat collapsing builds one from attacker and target, so
    that a weapon swap mid-fight does not read as a new event - pass the window
    they want rather than relying on a pattern match against free text.
    """
    text = (event or "").strip()
    if not text:
        return False
    if now is None:
        now = time.time()
    key, rule_cooldown = _classify(text)
    cooldown = rule_cooldown if cooldown is None else cooldown
    with _lock:
        last = _last_seen.get(key)
        if last is not None and now - last < cooldown:
            return False
        _last_seen[key] = now
        _prune()
    return True
