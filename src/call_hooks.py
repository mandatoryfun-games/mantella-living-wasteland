"""What a check-in caller rings ABOUT, from the save itself: a settlement attack this week, something the player
did that word of has got around, a rumour, who is travelling with them, the hour. Told only "check in, maybe
something on your mind", every caller opened with the same joke; a reason drawn from what has actually
happened gives each call its own opening and keeps it to things that are true in this playthrough.
"""
from __future__ import annotations

from pathlib import Path

from src import utils

logger = utils.get_logger()

HOOK_DAYS = 7.0            # how far back an event is still worth ringing about
MAX_EACH = 3


def _ago(days: float) -> str:
    if days < 1:
        return "today"
    if days < 2:
        return "yesterday"
    return f"{int(days)} days ago"


def _same_place(a: str, b: str) -> bool:
    """"Sanctuary" and "Sanctuary Hills" are one place: the game names a settlement both ways."""
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    return bool(a and b) and (a == b or a.startswith(b + " ") or b.startswith(a + " "))


def hooks(conversations_dir, radio_db, world_id: str, day: float, followers=(), caller: str = "",
          caller_seen_at: str = "") -> list[str]:
    """Reasons to ring, each a sentence for the caller's prompt; [] when the save holds nothing recent.
    caller_seen_at: the settlement the caller was last seen at - an attack there is one they lived through."""
    out: list[str] = []
    graph = Path(conversations_dir) / "memory_graph.db"
    conv = Path(conversations_dir) / "conversations.db"
    day_from = day - HOOK_DAYS
    try:
        from src.radio_news.attack_log import attack_facts
        for f in sorted(attack_facts(radio_db, world_id, day_from, day), key=lambda f: f.day or 0, reverse=True)[:MAX_EACH]:
            what = f.text.split(";")[0]
            if _same_place(caller_seen_at, (f.place or "").split(",")[0]):
                # they live there: they fought it, and asking the player whether they were there made them sound
                # like they had only heard about it
                out.append(f"{what[0].upper()}{what[1:]} {_ago(day - (f.day or day))}, where you are - you were there "
                           f"and lived through it. If it comes up, talk about it as someone who was there: how it "
                           f"went, what it cost, how you are since. Never tell it as news or ask whether you or they "
                           f"were there.")
            else:
                out.append(f"You heard that {what} {_ago(day - (f.day or day))}: ask whether they were there and "
                           f"whether everyone came through it.")
    except Exception as why:
        logger.warning(f"Call hooks: the attack log was not read ({why}); the caller rings without it")
    try:
        from src.radio_news import facts as news_facts
        if graph.exists():
            deeds = news_facts.graph_facts(graph, world_id, day_from, day, [], keep_names=True)
            for f in sorted(deeds, key=lambda f: f.day or 0, reverse=True)[:MAX_EACH]:
                where = f" at {f.place}" if f.place else ""
                out.append(f"Word reached you {_ago(day - (f.day or day))} that {f.text}{where}: ask them about it.")
        if conv.exists():
            for f in news_facts.rumours(conv, world_id, day_from, day, [])[:MAX_EACH]:
                out.append(f"A rumour going round where you are: {f.text} Ask if there is anything in it.")
    except Exception as why:
        logger.warning(f"Call hooks: the memory graph or rumours were not read ({why}); the caller rings without them")
    names = [n for n in followers if n and n != caller][:2]
    if names:
        out.append(f"Ask after {' and '.join(names)}, who you heard {'is' if len(names) == 1 else 'are'} travelling "
                   f"with them, and what they are all up to.")
    hour = (day % 1.0) * 24.0
    if hour >= 22.0 or hour < 5.0:
        out.append("It is the middle of the night where you are: you are on watch, or cannot sleep - say so, and "
                   "keep your voice down.")
    elif hour < 8.0:
        out.append("It is first thing in the morning where you are - you are up early, with a day's work ahead.")
    return out
